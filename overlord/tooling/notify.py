"""A notification on the desktop when Overlord waits for the user. Needs nothing but what the system brings."""
import json
import os
import shutil
import subprocess
import sys

CONFIG = "notifications.json"
# The texts come through the environment, so nothing in them can be read as code.
TOAST = """
[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
$x=[Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t=$x.GetElementsByTagName('text')
[void]$t.Item(0).AppendChild($x.CreateTextNode($env:OVERLORD_TITLE))
[void]$t.Item(1).AppendChild($x.CreateTextNode($env:OVERLORD_TEXT))
$app='{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($app).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""


def wanted(info_path):
    if os.environ.get("OVERLORD_NOTIFICATIONS") == "off" or os.environ.get("CI"):
        return False
    try:
        return json.loads((info_path.parent.parent / "_config" / CONFIG).read_text(encoding="utf-8")).get("desktop") is True
    except (OSError, ValueError, AttributeError):
        return False


def _command(title, text):
    if sys.platform == "win32":
        return ["powershell", "-NoProfile", "-NonInteractive", "-Command", TOAST]
    if sys.platform == "darwin":
        return ["osascript", "-e", "on run texts", "-e", "display notification (item 2 of texts) with title (item 1 of texts)",
                "-e", "end run", title, text]
    return ["notify-send", "--app-name=Overlord", "--", title, text]


def send(info_path, title, text):
    """Show it without waiting for it. A system that cannot is no problem of the workflow."""
    command = _command(title, text)
    if not wanted(info_path) or not shutil.which(command[0]):
        return False
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env={**os.environ, "OVERLORD_TITLE": title, "OVERLORD_TEXT": text},
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), start_new_session=os.name != "nt")
    except OSError:
        return False
    return True
