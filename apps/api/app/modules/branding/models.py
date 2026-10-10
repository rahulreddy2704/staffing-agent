"""Branding: agency logo, colors, templates."""

from app.modules.auth.models import Agency

# Branding is stored in Agency.settings["branding"]
# - logo_key: file storage key for uploaded logo (PNG/JPEG)
# - brand_name: display name for branded exports
# - accent_color: hex color for UI theming
# - resume_template: "classic" or "compact" for styled resumes
