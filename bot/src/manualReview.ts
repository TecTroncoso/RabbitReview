import { Probot } from "probot";
import axios from "axios";
import { isAuthorized } from "./auth.js";

const BACKEND_URL = process.env.BACKEND_URL || "http://localhost:8080";

// Phase 3.2 / 3.3 (ported from OpenReviewer `reviewcommands` + `commands.ts`)
const REVIEW_MARKER = "<!-- openrabbit:review -->";
const STICKY_TITLE = "🤖 Agent · Code review";
const BOT_LOGINS = ["open-rabbit[bot]", "open-rabbit", "openrabbit[bot]", process.env.BOT_NAME || "open-rabbit"];
// non-empty operator allowlist; empty => commands disabled (fail-closed)
const REVIEW_COMMAND_USERS = (process.env.REVIEW_COMMAND_USERS || "")
    .split(",").map(s => s.trim().toLowerCase()).filter(Boolean);

function isBotLoop(authorLogin: string, commentBody: string): boolean {
    if (BOT_LOGINS.map(b => b.toLowerCase()).includes((authorLogin || "").toLowerCase())) return true;
    if (commentBody.includes(REVIEW_MARKER) || commentBody.includes(STICKY_TITLE)) return true;
    return false;
}

function isOperator(login: string): boolean {
    if (REVIEW_COMMAND_USERS.length === 0) return false; // fail-closed
    return REVIEW_COMMAND_USERS.includes((login || "").toLowerCase());
}

type ReviewCommand = "review" | "resolve" | "ignore";
function parseCommand(text: string): ReviewCommand | null {
    const lowered = text.toLowerCase();
    // bot mention or /command
    if (/(@openrabbit\s+review|\/review)/.test(lowered)) return "review";
    if (/(@openrabbit\s+resolve|\/resolve)/.test(lowered)) return "resolve";
    if (/(@openrabbit\s+ignore|\/ignore)/.test(lowered)) return "ignore";
    return null;
}

/**
 * Manual Review Handler
 * 
 * Triggered when a user comments `/review` on a pull request.
 * This allows users to manually request a code review at any time.
 */
export default (app: Probot) => {
    app.on("issue_comment.created", async (context) => {
        const comment = context.payload.comment.body.trim();
        const authorLogin = context.payload.comment.user.login || "";

        // bot-loop prevention: never respond to ourselves / our own reviews
        if (isBotLoop(authorLogin, comment)) {
            return;
        }

        const command = parseCommand(comment);
        if (!command) {
            return;
        }

        const owner = context.payload.repository.owner.login;
        const repo = context.payload.repository.name;
        const prNumber = context.payload.issue.number;
        const installationId = context.payload.installation?.id;

        // `resolve` / `ignore` are operator-gated (non-empty allowlist; fail-closed)
        if (command === "resolve" || command === "ignore") {
            if (!isOperator(authorLogin)) {
                await context.octokit.issues.createComment({
                    ...context.issue(),
                    body: `[Unauthorized]: operator not allowlisted for \`${command}\`.`
                });
                return;
            }
            // Persist `ignore`; `resolve` is a no-op acknowledgement (threads are advisory).
            await context.octokit.issues.createComment({
                ...context.issue(),
                body: command === "ignore"
                    ? `${REVIEW_MARKER}
Ignoring this PR; no further automatic reviews.`
                    : `Marked resolved.`
            });
            return;
        }

        // command === "review"

        // Must be on a pull request, not a regular issue
        if (!context.payload.issue.pull_request) {
            await context.octokit.issues.createComment({
                ...context.issue(),
                body: "The `review` command can only be used on pull requests."
            });
            return;
        }

        if (!installationId) {
            app.log.error(`No installation ID found for manual review on ${owner}/${repo}#${prNumber}`);
            return;
        }

        // Check authorization if AUTH_ENABLED=true
        if (!await isAuthorized(owner, app)) {
            await context.octokit.issues.createComment({
                ...context.issue(),
                body: `[Unauthorized]: Owner "${owner}" is not registered. Please register for Open Rabbit to use this bot.`
            });
            return;
        }

        app.log.info(`Manual review requested for ${owner}/${repo}#${prNumber}`);

        // Post acknowledgment
        await context.octokit.issues.createComment({
            ...context.issue(),
            body: "Starting code review...\n\nI'll analyze your changes and post my findings shortly."
        });

        try {
            // Get PR details to find the branch
            const { data: pr } = await context.octokit.pulls.get({
                owner,
                repo,
                pull_number: prNumber,
            });

            // Get changed files
            const { data: files } = await context.octokit.pulls.listFiles({
                owner,
                repo,
                pull_number: prNumber,
            });

            // Filter to reviewable code files
            const reviewableExtensions = [
                '.ts', '.tsx', '.js', '.jsx', '.py', '.java', '.go',
                '.rs', '.rb', '.php', '.cs', '.cpp', '.c', '.h', '.hpp',
                '.swift', '.kt', '.scala', '.vue', '.svelte'
            ];

            const changedFiles = files
                .filter(file => {
                    if (file.status === 'removed') return false;
                    return reviewableExtensions.some(ext =>
                        file.filename.toLowerCase().endsWith(ext)
                    );
                })
                .map(file => file.filename);

            if (changedFiles.length === 0) {
                await context.octokit.issues.createComment({
                    ...context.issue(),
                    body: "No reviewable code files found in this PR. I can review files with these extensions: " +
                        reviewableExtensions.join(', ')
                });
                return;
            }

            // Call backend to trigger review
            const response = await axios.post(`${BACKEND_URL}/bot/review`, {
                owner,
                repo,
                pr_number: prNumber,
                branch: pr.head.ref,
                base_branch: pr.base.ref,  // Pass base branch for diff comparison
                installation_id: installationId,
                changed_files: changedFiles,
            }, {
                timeout: 30000,
                headers: { 'Content-Type': 'application/json' },
            });

            const { task_id } = response.data;

            app.log.info(`Manual review task created: ${task_id} for ${owner}/${repo}#${prNumber}`);

            // Note: The backend will post the review directly via /trigger-review
            // We don't need to poll for status - the review will appear automatically

        } catch (error: any) {
            app.log.error(`Error triggering manual review: ${error.message}`);

            let errorMessage = "An unexpected error occurred.";
            if (axios.isAxiosError(error)) {
                errorMessage = error.response?.data?.detail || error.message;
            }

            await context.octokit.issues.createComment({
                ...context.issue(),
                body: `Failed to start code review.\n\n**Error:** ${errorMessage}\n\nPlease try again or check the bot logs.`
            });
        }
    });
};
