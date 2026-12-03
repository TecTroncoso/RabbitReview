"""Routes package - API endpoint handlers."""
from . import user, events, feedback, bot, user_feedback

available_routers = [
    user.router,
    events.router,
    feedback.router,
    bot.router,
    user_feedback.router,
]