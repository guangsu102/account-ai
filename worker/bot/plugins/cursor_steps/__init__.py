"""Cursor Steps Sub-package."""

from worker.bot.plugins.cursor_steps.fingerprint import inject_device_fingerprint
from worker.bot.plugins.cursor_steps.captcha import handle_captcha
from worker.bot.plugins.cursor_steps.signup import (
    fill_signup_form,
    submit_verification_code,
    apply_promo_code,
)
from worker.bot.plugins.cursor_steps.credentials import (
    extract_bearer_token,
    extract_trial_end_date_and_level,
)
from worker.bot.plugins.cursor_steps.credit_card import fill_credit_card

__all__ = [
    "inject_device_fingerprint",
    "handle_captcha",
    "fill_signup_form",
    "submit_verification_code",
    "apply_promo_code",
    "extract_bearer_token",
    "extract_trial_end_date_and_level",
    "fill_credit_card",
]
