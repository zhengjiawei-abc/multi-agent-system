"""Server-side OTP transports. Never expose provider responses or request parameters."""
import json
import os
import smtplib
import ssl
from email.message import EmailMessage

from fastapi import HTTPException


def transport(channel, purpose):
    env = os.getenv
    if channel == "phone":
        ident = env("ALIBABA_CLOUD_ACCESS_KEY_ID")
        secret = env("ALIBABA_CLOUD_ACCESS_KEY_SECRET")
        sign = env("QF_SMS_SIGN_NAME")
        template = env("QF_SMS_TEMPLATE_" + purpose.upper()) or env("QF_SMS_TEMPLATE_CODE")
        if not all((ident, secret, sign, template)):
            raise HTTPException(503, "短信服务尚未配置，未发送验证码。")

        def sms(target, code):
            from alibabacloud_dysmsapi20170525.client import Client
            from alibabacloud_dysmsapi20170525.models import SendSmsRequest
            from alibabacloud_tea_openapi.utils_models import Config
            from darabonba.runtime import RuntimeOptions

            client = Client(Config(access_key_id=ident, access_key_secret=secret,
                                   endpoint="dysmsapi.aliyuncs.com", protocol="HTTPS"))
            request = SendSmsRequest(phone_numbers=target, sign_name=sign, template_code=template,
                                     template_param=json.dumps({"code": code}))
            result = client.send_sms_with_options(request, RuntimeOptions(
                connect_timeout=4000, read_timeout=8000, autoretry=False, max_attempts=1))
            if result.status_code != 200 or result.body.code != "OK":
                raise RuntimeError("SMS not accepted")
        return sms

    host, user, password = (env("QF_SMTP_" + k) for k in ("HOST", "USER", "PASSWORD"))
    if not all((host, user, password)):
        raise HTTPException(503, "邮件服务尚未配置，未发送验证码。")

    def email(target, code):
        msg = EmailMessage()
        msg["From"], msg["To"] = user, target
        msg["Subject"] = "QuantumFlow 注册验证" if purpose == "register" else "QuantumFlow 重置密码"
        msg.set_content(f"验证码：{code}，5 分钟内有效。请勿转发。")
        with smtplib.SMTP_SSL(host, int(env("QF_SMTP_PORT", "465")), timeout=10,
                              context=ssl.create_default_context()) as smtp:
            smtp.login(user, password)
            if smtp.send_message(msg, to_addrs=[target]):
                raise RuntimeError("Email not accepted")
    return email
