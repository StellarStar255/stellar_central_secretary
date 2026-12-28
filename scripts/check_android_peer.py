"""Isolated Android emulator fixture. Only accepts requests via adb reverse."""
import base64
import io
import sys
import time
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from secretary.server import Service

folder = Path(sys.argv[1])
service = Service(folder / 'library')
service.archive.configure('codex', False)
gateway = service.mobile
try:
    with patch('secretary.mobile.addresses', return_value=['127.0.0.1']), patch('secretary.mobile.socket.gethostname', return_value='Atlas'):
        service.ask_library = lambda *args, **kwargs: {'answer': 'Atlas sample answer', 'sources': []}
        gateway.enable(bind='127.0.0.1', advertise=False)
        invite = gateway.invitation()
        png = base64.b64decode(invite['qr'].split(',')[1])
        (folder / 'invite.png').write_bytes(png)
        qr = Image.open(io.BytesIO(png)).convert('RGB')
        image = Image.new('RGB', (720, 720), 'white')
        # The emulator samples a cropped region on the left of the image.
        image.paste(qr.resize((219, 219), Image.Resampling.NEAREST), (42, 250))
        image.save(folder / 'camera.png')
        (folder / 'port').write_text(str(gateway.server.server_port))
        while not (folder / 'stop').exists():
            pending = gateway.status()['pending']
            if pending:
                (folder / 'digits').write_text(pending[0]['code'])
                if (folder / 'approve').exists():
                    gateway.decide({'id': pending[0]['id'], 'approve': True})
                    (folder / 'approve').unlink()
            (folder / 'counts').write_text(str((len(gateway.state['devices']),len(service.archive.list()),len(gateway.chats.listing()['conversations']))))
            time.sleep(.5)
finally:
    gateway.stop(disable=True)
    service.close()
