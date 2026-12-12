"""Email HKA Fragment lewat SendPulse SMTP. Tanpa dependensi luar (smtplib bawaan Python).

Env:
  HKA_SMTP_HOST   default smtp-pulse.com
  HKA_SMTP_PORT   default 465 (SSL). 587 = STARTTLS
  HKA_SMTP_USER   login SMTP dari SendPulse (SMTP > Dashboard > Connection)
  HKA_SMTP_PASS   password SMTP dari SendPulse
  HKA_MAIL_FROM   alamat pengirim yang sudah diverifikasi di SendPulse
  HKA_MAIL_NAME   nama pengirim, default "HKA Fragment"
"""
import html as _h
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

HOST = os.environ.get('HKA_SMTP_HOST', 'smtp-pulse.com').strip()
PORT = int(os.environ.get('HKA_SMTP_PORT', 465))
USER = os.environ.get('HKA_SMTP_USER', '').strip()
PASS = os.environ.get('HKA_SMTP_PASS', '').strip()
FROM = os.environ.get('HKA_MAIL_FROM', '').strip()
NAME = os.environ.get('HKA_MAIL_NAME', 'HKA Fragment').strip()



def ready():
    return bool(USER and PASS and FROM)


def send(to, subject, html, text):
    m = EmailMessage()
    m['Subject'] = subject
    m['From'] = f'{NAME} <{FROM}>'
    m['To'] = to
    m['Date'] = formatdate(localtime=False)
    m['Message-ID'] = make_msgid(domain=FROM.split('@')[-1] or 'hka.local')
    m['Auto-Submitted'] = 'auto-generated'
    m.set_content(text)
    m.add_alternative(html, subtype='html')
    ctx = ssl.create_default_context()
    if PORT == 465:
        s = smtplib.SMTP_SSL(HOST, PORT, timeout=15, context=ctx)
    else:
        s = smtplib.SMTP(HOST, PORT, timeout=15)
        s.starttls(context=ctx)
    try:
        s.login(USER, PASS)
        s.send_message(m)
    finally:
        try:
            s.quit()
        except Exception:
            pass


T = {
    'id': {
        'auth': ('Kode masuk HKA Fragment', 'Kode masuk atau daftar', 'Masukkan kode ini di HKA Fragment untuk masuk atau membuat akun.'),
        'reset': ('Reset kata sandi HKA Fragment', 'Reset kata sandi', 'Masukkan kode ini untuk membuat kata sandi baru.'),
        'recover': ('Pemulihan akun HKA Fragment', 'Pemulihan akun', 'Masukkan kode ini untuk memulihkan akun. Semua perangkat akan dikeluarkan.'),
        'verify': ('Verifikasi email HKA Fragment', 'Verifikasi email', 'Masukkan kode ini untuk memastikan email ini milikmu.'),
        'email_change': ('Konfirmasi email baru HKA Fragment', 'Konfirmasi email baru', 'Masukkan kode ini untuk memakai email ini di akunmu.'),
        'valid': 'Berlaku 10 menit. Jangan bagikan kode ini ke siapa pun, termasuk tim HKA.',
        'ignore': 'Bukan kamu yang meminta? Abaikan email ini, akunmu tetap aman.',
        'login': ('Login baru di HKA Fragment', 'Login baru', 'Akunmu baru saja dipakai untuk masuk.'),
        'device': ('Perangkat baru masuk ke HKA Fragment', 'Perangkat baru', 'Akunmu dipakai masuk dari perangkat yang belum pernah dikenali.'),
        'when': 'Waktu', 'dev': 'Perangkat', 'ip': 'Alamat IP', 'how': 'Cara masuk',
        'notyou': 'Bukan kamu? Segera ganti kata sandi dan keluarkan semua perangkat di Pengaturan > Keamanan.',
        'foot': 'Email otomatis dari HKA Fragment. Jangan dibalas.',
    },
    'en': {
        'auth': ('Your HKA Fragment sign-in code', 'Sign-in or sign-up code', 'Enter this code in HKA Fragment to sign in or create your account.'),
        'reset': ('Reset your HKA Fragment password', 'Password reset', 'Enter this code to set a new password.'),
        'recover': ('HKA Fragment account recovery', 'Account recovery', 'Enter this code to recover your account. All devices will be signed out.'),
        'verify': ('Verify your HKA Fragment email', 'Email verification', 'Enter this code to confirm this email is yours.'),
        'email_change': ('Confirm your new HKA Fragment email', 'Confirm new email', 'Enter this code to use this email on your account.'),
        'valid': 'Valid for 10 minutes. Never share this code with anyone, including the HKA team.',
        'ignore': "Didn't request this? Ignore this email, your account stays safe.",
        'login': ('New sign-in to HKA Fragment', 'New sign-in', 'Your account was just used to sign in.'),
        'device': ('New device signed in to HKA Fragment', 'New device', 'Your account was used to sign in from a device we have not seen before.'),
        'when': 'Time', 'dev': 'Device', 'ip': 'IP address', 'how': 'Method',
        'notyou': 'Not you? Change your password and sign out all devices in Settings > Security right away.',
        'foot': 'Automated email from HKA Fragment. Do not reply.',
    },
}


def _shell(title, body_html):
    e = _h.escape
    return (
        '<!doctype html><html><body style="margin:0;background:#0F1012;padding:24px 12px;'
        'font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#EDEEF0">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center">'
        '<table role="presentation" width="440" style="max-width:440px;width:100%;background:#16171A;'
        'border:1px solid #2A2C31;border-radius:12px"><tr><td style="padding:28px 24px">'
        '<div style="font-size:26px;font-weight:800;letter-spacing:.14em;color:#fff">HKA</div>'
        f'<h1 style="margin:22px 0 6px;font-size:20px;font-weight:600;color:#fff">{e(title)}</h1>'
        f'{body_html}'
        '</td></tr></table></td></tr></table></body></html>'
    )


def _foot(t):
    return f'<p style="margin:24px 0 0;font-size:12px;color:#6C7078">{_h.escape(t["foot"])}</p>'


def code_mail(purpose, code, lang='en'):
    t = T.get(lang) or T['en']
    subj, title, lead = t[purpose]
    pretty = '-'.join(code[i:i + 4] for i in range(0, len(code), 4))
    e = _h.escape
    body = (
        f'<p style="margin:0 0 18px;font-size:14px;line-height:1.55;color:#9B9FA7">{e(lead)}</p>'
        '<div style="background:#202226;border:1px solid #2A2C31;border-radius:10px;padding:16px 8px;text-align:center;'
        f'font:700 24px/1.2 ui-monospace,Menlo,Consolas,monospace;letter-spacing:.12em;color:#fff">{e(pretty)}</div>'
        f'<p style="margin:18px 0 0;font-size:13px;line-height:1.55;color:#9B9FA7">{e(t["valid"])}</p>'
        f'<p style="margin:8px 0 0;font-size:13px;line-height:1.55;color:#9B9FA7">{e(t["ignore"])}</p>'
        + _foot(t)
    )
    text = f'{lead}\n\n{pretty}\n\n{t["valid"]}\n{t["ignore"]}\n'
    return subj, _shell(title, body), text


def alert_mail(kind, info, lang='en'):
    t = T.get(lang) or T['en']
    subj, title, lead = t[kind]
    e = _h.escape
    rows = ''.join(
        f'<tr><td style="padding:6px 0;font-size:13px;color:#6C7078;width:34%">{e(t[k])}</td>'
        f'<td style="padding:6px 0;font-size:13px;color:#EDEEF0">{e(str(info.get(k, "")))}</td></tr>'
        for k in ('when', 'dev', 'ip', 'how'))
    body = (
        f'<p style="margin:0 0 14px;font-size:14px;line-height:1.55;color:#9B9FA7">{e(lead)}</p>'
        f'<table role="presentation" width="100%" style="border-top:1px solid #2A2C31;border-bottom:1px solid #2A2C31">{rows}</table>'
        f'<p style="margin:16px 0 0;font-size:13px;line-height:1.55;color:#F2B8B5">{e(t["notyou"])}</p>'
        + _foot(t)
    )
    text = f'{lead}\n\n' + '\n'.join(f'{t[k]}: {info.get(k, "")}' for k in ('when', 'dev', 'ip', 'how')) + f'\n\n{t["notyou"]}\n'
    return subj, _shell(title, body), text
