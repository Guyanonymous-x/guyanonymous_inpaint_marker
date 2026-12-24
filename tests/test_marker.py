"""Self-test: python -m unittest discover -s tests

Uses a made-up picture, the real server and a stand-in for Forge. Nothing is rendered and nothing leaves this computer.
"""
import base64
import importlib.util
import json
import struct
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zlib
from argparse import Namespace
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'skills' / 'inpaint-marker' / 'scripts' / 'marker.py'
spec = importlib.util.spec_from_file_location('marker', SCRIPT)
marker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(marker)

PARAMETERS = ('A yellow ball, "quoted, words".\nNegative prompt: blurry\n'
              'Steps: 20, Sampler: Euler, Schedule type: Simple, CFG scale: 7, Seed: 5, Size: 8x8, Model: testModel')


def chunk(kind, body):
    return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))


def png(width, height, parameters=''):
    data = marker.PNG_SIGNATURE + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
    if parameters:
        data += chunk(b'tEXt', b'parameters\x00' + parameters.encode('latin-1'))
    return data + chunk(b'IDAT', zlib.compress((b'\x00' + bytes(width * 3)) * height)) + chunk(b'IEND', b'')


def data_url(data):
    return 'data:image/png;base64,' + base64.b64encode(data).decode('ascii')


def serve(handler):
    server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f'http://127.0.0.1:{server.server_address[1]}'


class RoundTrip(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        marker.RETURNS = root / 'returns'
        self.picture = root / 'renders' / '00001-test.png'
        self.picture.parent.mkdir()
        self.picture.write_bytes(png(8, 8, PARAMETERS))
        self.marker = marker.Marker('Test session', [self.picture.parent])
        self.server, self.address = serve(marker.make_handler(self.marker))
        self.addCleanup(self.server.server_close)

    def call(self, path, payload=None, key=None):
        headers = {} if payload is None else {'X-Marker-Key': self.marker.key if key is None else key}
        body = None if payload is None else json.dumps(payload).encode()
        with urllib.request.urlopen(urllib.request.Request(self.address + path, body, headers), timeout=10) as answer:
            return answer.read()

    def send(self):
        image_id = json.loads(self.call('/api/state'))['images'][0]['id']
        spot = {'note': 'make it red', 'box': [1, 1, 2, 2], 'mask': data_url(png(8, 8))}
        self.call('/api/send', {'choice': 'repaint', 'images': [{
            'id': image_id, 'width': 8, 'height': 8, 'overall': '', 'spots': [spot],
            'mask': data_url(png(8, 8)), 'marked': data_url(png(8, 8))}]})
        return self.marker.folder

    def test_page_and_state(self):
        self.assertIn(b'Inpaint Marker', self.call('/'))
        state = json.loads(self.call('/api/state'))
        self.assertEqual([item['name'] for item in state['images']], ['00001-test.png'])
        self.assertEqual(state['images'][0]['parameters'], PARAMETERS)

    def test_other_pages_cannot_write(self):
        with self.assertRaises(urllib.error.HTTPError) as refused:
            self.call('/api/send', {'choice': 'notes', 'images': []}, key='wrong')
        self.assertEqual(refused.exception.code, 403)
        refused.exception.close()

    def test_drafts_are_kept(self):
        image_id = json.loads(self.call('/api/state'))['images'][0]['id']
        draft = {'spots': [], 'overall': 'warmer light'}
        self.call('/api/draft', {'id': image_id, 'draft': draft})
        self.assertEqual(json.loads(self.call('/api/state'))['images'][0]['draft'], draft)

    def test_package(self):
        folder = self.send()
        self.assertEqual((folder / '00001-test.png').read_bytes(), self.picture.read_bytes())
        notes = json.loads((folder / 'notes.json').read_text(encoding='utf-8'))
        record = notes['images'][0]
        self.assertEqual(record['parsed']['Seed'], '5')
        self.assertEqual(record['parsed']['negative_prompt'], 'blurry')
        self.assertEqual(record['spots'][0]['note'], 'make it red')
        for name in (record['mask'], record['marked'], record['spots'][0]['mask']):
            self.assertTrue((folder / name).is_file(), name)
        self.assertIn('make it red', (folder / 'NOTES.md').read_text(encoding='utf-8'))

    def test_repaint_against_a_stand_in(self):
        folder = self.send()
        received = []
        busy = [1]

        class Forge(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def answer(self, body):
                data = json.dumps(body).encode()
                self.send_response(200)
                self.send_header('Content-Length', str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.startswith('/sdapi/v1/progress'):
                    return self.answer({'state': {'job_count': busy[0]}})
                return self.answer({'sd_model_checkpoint': 'testModel.safetensors'})

            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                self.answer({'images': [received[-1]['init_images'][0]], 'info': json.dumps({'infotexts': ['done']})})

        server, address = serve(Forge)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        options = Namespace(package=str(folder), forge=address, denoise=0.6, seed=-1, prompts=None, only=None,
                            any_model=False, dry_run=False)
        with redirect_stdout(StringIO()):
            self.assertEqual(marker.command_repaint(options), 3)
            self.assertEqual(received, [])
            busy[0] = 0
            self.assertEqual(marker.command_repaint(options), 0)
        self.assertEqual(len(received), 1)
        self.assertEqual((received[0]['steps'], received[0]['scheduler'], received[0]['width']), (20, 'Simple', 8))
        self.assertTrue((folder / '00001-test.fixed.png').is_file())

    def tearDown(self):
        self.server.shutdown()


if __name__ == '__main__':
    unittest.main()
