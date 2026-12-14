import smtplib
import os
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv

load_dotenv()


def send_invite_email(to_email: str, invite_url: str, from_name: str = "Admin") -> bool:
    smtp_user = os.getenv("SMTP_USER", "")
    smtp_pass = os.getenv("SMTP_PASS", "")
    if not smtp_user or not smtp_pass:
        return False  # SMTP not configured — caller shows the link instead

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"You've been invited to join the Lead Dashboard"
    msg["From"] = f"{from_name} <{smtp_user}>"
    msg["To"] = to_email

    html = f"""
    <div style="font-family:sans-serif;max-width:480px;margin:0 auto;">
      <h2 style="color:#1e293b;">You've been invited</h2>
      <p>{from_name} invited you to join the Lead Management Dashboard.</p>
      <a href="{invite_url}"
         style="display:inline-block;background:#2563eb;color:#fff;padding:12px 24px;
                border-radius:6px;text-decoration:none;font-weight:600;">
        Accept Invite
      </a>
      <p style="margin-top:16px;font-size:12px;color:#64748b;">
        Or copy this link: {invite_url}
      </p>
    </div>
    """
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(os.getenv("SMTP_HOST", "smtp.gmail.com"),
                          int(os.getenv("SMTP_PORT", 587))) as server:
            server.starttls()
            server.login(smtp_user, smtp_pass)
            server.sendmail(smtp_user, to_email, msg.as_string())
        return True
    except Exception as exc:
        print(f"[email] Failed to send invite to {to_email}: {exc}")
        return False
