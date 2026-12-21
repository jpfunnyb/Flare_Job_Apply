"""Windows pop-up notifications for when Flare needs the person.

The dashboard window shows its own pop-ups while it is open (they jump straight to the right page when
clicked). This module is the backup for when the window is closed or pop-ups are blocked there: it asks
Windows to show a toast with a "Take me there" button. Nothing here ever leaves the computer."""
import base64
import os
import subprocess
from xml.sax.saxutils import escape, quoteattr

# PowerShell's registered app id: lets a script show a normal Windows toast without installing anything.
APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"


def toast_xml(title, body, url):
    u = quoteattr(url)
    return (f'<toast activationType="protocol" launch={u} scenario="reminder">'
            f'<visual><binding template="ToastGeneric"><text>{escape(title)}</text><text>{escape(body)}</text>'
            f'<text placement="attribution">Flare</text></binding></visual>'
            f'<actions><action content="Take me there" activationType="protocol" arguments={u}/>'
            f'<action content="Later" activationType="system" arguments="dismiss"/></actions>'
            f'<audio src="ms-winsoundevent:Notification.Reminder"/></toast>')


def windows_toast(title, body, url):
    """Show a Windows toast. Returns True if it was handed to Windows."""
    if os.name != "nt":
        return False
    xml = toast_xml(title, body, url).replace("'", "''")
    ps = ("[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
          "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null;"
          "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
          f"$x.LoadXml('{xml}');"
          "$t = New-Object Windows.UI.Notifications.ToastNotification $x;"
          f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{APP_ID}').Show($t)")
    enc = base64.b64encode(ps.encode("utf-16-le")).decode()
    try:
        subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return True
    except Exception:
        return False
