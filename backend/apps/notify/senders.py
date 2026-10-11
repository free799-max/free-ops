"""通知发送层：按渠道类型分发到钉钉/企业微信/飞书/邮件/自定义 Webhook。

对外入口是 notify_send(channels, title, content, source="")，逐渠道发送，
每次发送落一条 NotifyRecord，返回 [{"channel", "success", "error"}]。
"""

import base64
import hashlib
import hmac
import time
import urllib.parse
from email.mime.text import MIMEText
from smtplib import SMTP, SMTP_SSL

import requests
from django.utils import timezone

from .models import NotifyChannel, NotifyRecord

REQUEST_TIMEOUT = 10


def send_dingtalk(config, title, content):
    webhook = config["webhook"]
    secret = config.get("secret")
    if secret:
        timestamp = str(round(time.time() * 1000))
        sign = base64.b64encode(
            hmac.new(secret.encode("utf-8"),
                     f"{timestamp}\n{secret}".encode("utf-8"),
                     digestmod=hashlib.sha256).digest()).decode("utf-8")
        sep = "&" if urllib.parse.urlparse(webhook).query else "?"
        webhook = (f"{webhook}{sep}timestamp={timestamp}"
                   f"&sign={urllib.parse.quote_plus(sign)}")
    resp = requests.post(webhook, json={
        "msgtype": "markdown",
        "markdown": {"title": title, "text": f"### {title}\n\n{content}"},
    }, timeout=REQUEST_TIMEOUT)
    data = resp.json()
    if data.get("errcode") != 0:
        raise RuntimeError(
            f"钉钉返回错误: {data.get('errcode')} {data.get('errmsg')}")


def send_wecom(config, title, content):
    resp = requests.post(config["webhook"], json={
        "msgtype": "markdown",
        "markdown": {"content": f"### {title}\n{content}"},
    }, timeout=REQUEST_TIMEOUT)
    data = resp.json()
    if data.get("errcode") != 0:
        raise RuntimeError(
            f"企业微信返回错误: {data.get('errcode')} {data.get('errmsg')}")


def send_feishu(config, title, content):
    payload = {
        "msg_type": "text",
        "content": {"text": f"{title}\n{content}"},
    }
    secret = config.get("secret")
    if secret:
        timestamp = str(int(time.time()))
        sign = base64.b64encode(
            hmac.new(f"{timestamp}\n{secret}".encode("utf-8"),
                     b"", digestmod=hashlib.sha256).digest()).decode("utf-8")
        payload.update({"timestamp": timestamp, "sign": sign})
    resp = requests.post(config["webhook"], json=payload,
                         timeout=REQUEST_TIMEOUT)
    data = resp.json()
    if data.get("code") != 0:
        raise RuntimeError(
            f"飞书返回错误: {data.get('code')} {data.get('msg')}")


def send_email(config, title, content):
    host = config["host"]
    port = int(config["port"])
    from_addr = config["from_addr"]
    to_addrs = config["to_addrs"]
    if config.get("use_ssl"):
        server = SMTP_SSL(host, port, timeout=REQUEST_TIMEOUT)
    else:
        server = SMTP(host, port, timeout=REQUEST_TIMEOUT)
        server.starttls()
    try:
        if config.get("username"):
            server.login(config["username"], config.get("password") or "")
        msg = MIMEText(content, "plain", "utf-8")
        msg["Subject"] = title
        msg["From"] = from_addr
        msg["To"] = ",".join(to_addrs)
        server.sendmail(from_addr, to_addrs, msg.as_string())
    finally:
        server.quit()


def send_webhook(config, title, content):
    resp = requests.post(
        config["url"],
        json={
            "title": title,
            "content": content,
            "source": config.get("source", ""),
            "time": timezone.now().isoformat(),
        },
        headers=config.get("headers") or {},
        timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()


SENDERS = {
    "dingtalk": send_dingtalk,
    "wecom": send_wecom,
    "feishu": send_feishu,
    "email": send_email,
    "webhook": send_webhook,
}


def notify_send(channels, title, content, source=""):
    """向一批渠道发送通知，逐渠道写 NotifyRecord。

    channels 为 NotifyChannel 查询集/列表；跳过 enabled=False 的渠道。
    单个渠道失败不影响其他渠道。返回
    [{"channel": 名称, "success": bool, "error": str}]。
    """
    results = []
    for channel in channels:
        if not channel.enabled:
            continue
        sender = SENDERS.get(channel.channel_type)
        error = ""
        try:
            if sender is None:
                raise RuntimeError(f"未知渠道类型: {channel.channel_type}")
            sender(channel.config or {}, title, content)
        except Exception as e:  # noqa: BLE001 单个渠道失败不阻断其他渠道
            error = str(e)
        NotifyRecord.objects.create(
            channel=channel, title=title, content=content,
            status="failed" if error else "success",
            error=error, source=source)
        results.append({
            "channel": channel.name,
            "success": not error,
            "error": error,
        })
    return results
