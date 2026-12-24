#!/usr/bin/env python3
"""Guyanonymous Inpaint Marker.

A local page where you mark the spots on generated pictures that need fixing, type what to fix, and send it
all back to the AI session that opened the page. Python standard library only.

    python marker.py open --session "SESSION TITLE" PICTURE_OR_FOLDER [...]
    python marker.py repaint PACKAGE_FOLDER [--dry-run]

"open" serves the page on 127.0.0.1 until you press Send back or Close, then prints where the package is and
exits. A session runs it in the background, so the session is woken the moment it exits.
The original pictures are only ever read.
"""
import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import struct
import sys
import threading
import urllib.error
import urllib.request
import zlib
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

VERSION = '1.2'
HERE = Path(__file__).resolve().parent
# Where sent marks are saved. Change it with --returns or the INPAINT_MARKER_RETURNS environment variable.
RETURNS = Path(os.environ.get('INPAINT_MARKER_RETURNS') or Path.home() / 'InpaintMarker')
PICTURES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp'}
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
CHOICES = {
    'repaint': 'Repaint the marked spots now.',
    'plan': 'Tell me the plan first, then wait for my go.',
    'notes': 'Only take my notes. Do not repaint.',
}


# ---------------------------------------------------------------- reading pictures

def png_details(path):
    """Width, height and every text chunk of a PNG; (0, 0, {}) for anything else."""
    width = height = 0
    texts = {}
    with open(path, 'rb') as stream:
        if stream.read(8) != PNG_SIGNATURE:
            return width, height, texts
        while True:
            header = stream.read(8)
            if len(header) < 8:
                break
            length, kind = struct.unpack('>I4s', header)
            if kind == b'IEND':
                break
            if kind not in (b'IHDR', b'tEXt', b'zTXt', b'iTXt'):
                stream.seek(length + 4, os.SEEK_CUR)
                continue
            body = stream.read(length)
            stream.seek(4, os.SEEK_CUR)
            if kind == b'IHDR':
                width, height = struct.unpack('>II', body[:8])
                continue
            keyword, _, rest = body.partition(b'\x00')
            try:
                if kind == b'tEXt':
                    value = rest.decode('latin-1')
                elif kind == b'zTXt':
                    value = zlib.decompress(rest[1:]).decode('latin-1')
                else:
                    compressed = rest[0]
                    _, _, remainder = rest[2:].partition(b'\x00')
                    _, _, content = remainder.partition(b'\x00')
                    value = (zlib.decompress(content) if compressed else content).decode('utf-8', 'replace')
            except (zlib.error, IndexError):
                continue
            texts[keyword.decode('latin-1')] = value
    return width, height, texts


def parse_parameters(text):
    """Split Forge's "parameters" text into prompt, negative prompt and the settings the repaint needs."""
    lines = text.strip().split('\n') if text.strip() else []
    settings = lines.pop() if lines and lines[-1].startswith('Steps: ') else ''
    prompt, negative = [], []
    target = prompt
    for line in lines:
        if line.startswith('Negative prompt: '):
            target = negative
            line = line[len('Negative prompt: '):]
        target.append(line)
    parsed = {'prompt': '\n'.join(prompt).strip(), 'negative_prompt': '\n'.join(negative).strip(),
              'settings': settings}
    for key in ('Steps', 'Sampler', 'Schedule type', 'CFG scale', 'Seed', 'Size', 'Model', 'Model hash'):
        match = re.search(r'(?:^|, )' + re.escape(key) + r': ("(?:[^"\\]|\\.)*"|[^,]*)', settings)
        if match:
            parsed[key] = match.group(1).strip()
    return parsed


def sidecar(path):
    return path.with_suffix('.txt')


def picture_details(path):
    width, height, texts = png_details(path) if path.suffix.lower() == '.png' else (0, 0, {})
    raw = texts.get('parameters', '')
    if not raw and sidecar(path).is_file():
        raw = sidecar(path).read_text(encoding='utf-8-sig', errors='replace')
    return {'width': width, 'height': height, 'parameters': raw, 'parsed': parse_parameters(raw),
            'png_text': texts}


def picture_id(path):
    return hashlib.sha1(str(path).encode('utf-8')).hexdigest()[:16]


# ---------------------------------------------------------------- small files

def read_json(path, fallback):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return fallback


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_name(path.name + '.part')
    scratch.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding='utf-8')
    os.replace(scratch, path)


def decode_data_url(value):
    prefix = 'data:image/png;base64,'
    if not value.startswith(prefix):
        raise ValueError('a picture from the page was not a PNG')
    return base64.b64decode(value[len(prefix):])


# ---------------------------------------------------------------- the package that goes back

def notes_text(package):
    lines = [f"# Picture marks for: {package['session']}",
             f"Sent: {package['sent']}",
             f"Asked for: {CHOICES[package['choice']]}",
             '',
             'Originals were not changed. The copies, the masks (white = repaint) and the marked previews are in '
             'this folder. Spot numbers match the numbers drawn on the marked preview.']
    for number, record in enumerate(package['images'], 1):
        lines += ['', f"## {number}. {record['name']}",
                  f"- Original: {record['original']}",
                  f"- Size: {record['width']} x {record['height']}",
                  f"- Copy: {record['copy']}",
                  f"- Marked preview: {record['marked']}"]
        if record['mask']:
            lines.append(f"- Mask, all spots: {record['mask']}")
        if record['overall']:
            lines.append(f"- Whole picture: {record['overall']}")
        if record['spots']:
            lines += ['', '### Spots']
            for spot in record['spots']:
                where = ''
                if spot['box']:
                    left, top, width, height = spot['box']
                    where = f'(left {left}, top {top}, {width} wide, {height} high) '
                lines.append(f"{spot['number']}. {where}{spot['note'] or '(no note)'}")
                if spot['mask']:
                    lines.append(f"   mask: {spot['mask']}")
        lines += ['', '### Metadata', '```', record['parameters'] or '(the picture carries no settings)', '```']
    return '\n'.join(lines) + '\n'


def summary_text(package, folder):
    lines = [f"MARKS RECEIVED for \"{package['session']}\"",
             f"Read: {folder / 'NOTES.md'}",
             f"Package folder: {folder}",
             f"Asked for: {CHOICES[package['choice']]}"]
    for record in package['images']:
        lines.append(f"  {record['name']}: {len(record['spots'])} spot(s)"
                     + (', note on the whole picture' if record['overall'] else ''))
    return '\n'.join(lines)


class Marker:
    def __init__(self, session, sources, deep=False):
        self.session = session
        self.sources = [Path(source).resolve() for source in sources]
        self.deep = deep
        self.slug = re.sub(r'[^a-z0-9]+', '-', session.lower()).strip('-')[:60] or 'session'
        # One draft per picture, so half-done marks survive a restart or a hand-over to another session.
        self.drafts = RETURNS / 'drafts'
        self.settings_file = RETURNS / 'settings.json'
        self.key = secrets.token_hex(16)
        self.lock = threading.Lock()
        self.known = {}
        self.package = None
        self.folder = None

    def pictures(self):
        """Pictures in the named files and folders, oldest first. Looked up again on every Refresh."""
        found = {}
        for source in self.sources:
            if source.is_dir():
                candidates = source.rglob('*') if self.deep else source.glob('*')
            else:
                candidates = [source]
            for item in candidates:
                if item.is_file() and item.suffix.lower() in PICTURES:
                    found[picture_id(item)] = item
        self.known = dict(sorted(found.items(), key=lambda entry: (entry[1].stat().st_mtime, entry[1].name)))
        return self.known

    def state(self):
        images = []
        for image_id, path in self.pictures().items():
            images.append({'id': image_id, 'name': path.name, 'folder': str(path.parent),
                           'parameters': picture_details(path)['parameters'], 'draft': read_json(self.drafts / f'{image_id}.json', None)})
        return {'images': images, 'choice': read_json(self.settings_file, {}).get('choice', '')}

    def save_draft(self, image_id, draft):
        if image_id not in self.known:
            raise KeyError('unknown picture')
        with self.lock:
            write_json(self.drafts / f'{image_id}.json', draft)

    def send(self, payload):
        choice = payload.get('choice')
        if choice not in CHOICES:
            raise ValueError('pick what should happen when the marks arrive')
        entries = payload.get('images') or []
        if not entries:
            raise ValueError('nothing is marked yet')
        if any(entry.get('id') not in self.known for entry in entries):
            raise ValueError('a marked picture is gone; press Refresh')
        sent = datetime.now()
        folder = RETURNS / f'{sent:%Y-%m-%d_%H%M%S}_{self.slug}'
        attempt = 1
        while folder.exists():
            attempt += 1
            folder = RETURNS / f'{sent:%Y-%m-%d_%H%M%S}_{self.slug}_{attempt}'
        folder.mkdir(parents=True)
        records = [self.pack(folder, number, entry) for number, entry in enumerate(entries, 1)]
        package = {'session': self.session, 'sent': f'{sent:%Y-%m-%d %H:%M:%S}', 'choice': choice,
                   'marker_version': VERSION, 'images': records}
        write_json(folder / 'notes.json', package)
        (folder / 'NOTES.md').write_text(notes_text(package), encoding='utf-8')
        write_json(self.settings_file, {'choice': choice})
        # The marks now live in the package, so the pictures start clean next time.
        for entry in entries:
            (self.drafts / f"{entry['id']}.json").unlink(missing_ok=True)
        self.package, self.folder = package, folder
        return folder

    def pack(self, folder, number, entry):
        source = self.known[entry['id']]
        # Same file name from two different folders: the second one gets its own numbered subfolder.
        target = folder / str(number) if (folder / source.name).exists() else folder
        target.mkdir(exist_ok=True)
        shutil.copy2(source, target / source.name)
        if sidecar(source).is_file():
            shutil.copy2(sidecar(source), target / sidecar(source).name)

        def inside(name):
            return (target / name).relative_to(folder).as_posix()

        def save(label, data_url):
            name = f'{source.stem}.{label}.png'
            (target / name).write_bytes(decode_data_url(data_url))
            return inside(name)

        details = picture_details(source)
        spots = []
        for index, spot in enumerate(entry.get('spots') or [], 1):
            spots.append({'number': index, 'note': (spot.get('note') or '').strip(), 'box': spot.get('box'),
                          'mask': save(f'mask{index}', spot['mask']) if spot.get('mask') else ''})
        return {'name': source.name, 'original': str(source), 'copy': inside(source.name),
                'width': details['width'] or entry.get('width'), 'height': details['height'] or entry.get('height'),
                'overall': (entry.get('overall') or '').strip(), 'spots': spots,
                'mask': save('mask', entry['mask']) if entry.get('mask') else '',
                'marked': save('marked', entry['marked']),
                'parameters': details['parameters'], 'parsed': details['parsed'], 'png_text': details['png_text']}


# ---------------------------------------------------------------- the page

def page_html(marker):
    config = json.dumps({'session': marker.session, 'key': marker.key, 'version': VERSION}).replace('<', '\\u003c')
    return (HERE / 'page.html').read_text(encoding='utf-8').replace('__CONFIG__', config).encode('utf-8')


def make_handler(marker):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, body, kind='application/json'):
            if isinstance(body, dict):
                body = json.dumps(body).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def local(self):
            """Refuse requests that reached this server under any other host name."""
            port = self.server.server_address[1]
            return self.headers.get('Host') in (f'127.0.0.1:{port}', f'localhost:{port}')

        def do_GET(self):
            if not self.local():
                return self.reply(403, {'error': 'local only'})
            parts = urlsplit(self.path)
            if parts.path == '/':
                return self.reply(200, page_html(marker), 'text/html; charset=utf-8')
            if parts.path == '/api/state':
                return self.reply(200, marker.state())
            if parts.path == '/image':
                path = marker.known.get(parse_qs(parts.query).get('id', [''])[0])
                if path and path.is_file():
                    return self.reply(200, path.read_bytes(), PICTURES[path.suffix.lower()])
            return self.reply(404, {'error': 'not found'})

        def do_POST(self):
            # Only this page knows the key, so no other web page can write or send through this server.
            if not self.local() or not secrets.compare_digest(self.headers.get('X-Marker-Key', ''), marker.key):
                return self.reply(403, {'error': 'not allowed'})
            try:
                payload = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                if self.path == '/api/draft':
                    marker.save_draft(payload['id'], payload['draft'])
                    return self.reply(200, {'ok': True})
                if self.path == '/api/send':
                    with marker.lock:
                        if marker.package:
                            return self.reply(409, {'error': 'already sent'})
                        folder = marker.send(payload)
                    self.reply(200, {'folder': str(folder)})
                    return threading.Thread(target=self.server.shutdown, daemon=True).start()
                if self.path == '/api/close':
                    self.reply(200, {'ok': True})
                    return threading.Thread(target=self.server.shutdown, daemon=True).start()
                return self.reply(404, {'error': 'not found'})
            except (ValueError, KeyError, OSError) as problem:
                return self.reply(400, {'error': str(problem)})

    return Handler


def command_open(options):
    global RETURNS
    if options.returns:
        RETURNS = Path(options.returns).resolve()
    marker = Marker(options.session, options.paths, options.deep)
    for source in marker.sources:
        if not source.exists():
            print(f'Not there yet (it shows up after Refresh once it exists): {source}')
    server = ThreadingHTTPServer(('127.0.0.1', options.port), make_handler(marker))
    server.daemon_threads = True
    print(f'MARKER PAGE: http://127.0.0.1:{server.server_address[1]}/', flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()
    if marker.package:
        print(summary_text(marker.package, marker.folder))
    else:
        print('CLOSED without sending. Marks typed so far are kept and come back next time.')
    return 0


# ---------------------------------------------------------------- repainting in Forge

def forge_call(base, path, payload=None):
    data = None if payload is None else json.dumps(payload).encode('utf-8')
    request = urllib.request.Request(base.rstrip('/') + path, data=data, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=1800) as response:
        return json.loads(response.read())


def repaint_payload(folder, record, wanted, options):
    """One Forge img2img inpaint request built from the picture's own settings."""
    parsed = record['parsed']

    def encoded(name):
        return base64.b64encode((folder / name).read_bytes()).decode('ascii')

    payload = {'init_images': [encoded(record['copy'])], 'mask': encoded(record['mask']),
               'prompt': wanted.get('prompt', parsed.get('prompt', '')),
               'negative_prompt': wanted.get('negative_prompt', parsed.get('negative_prompt', '')),
               'width': record['width'], 'height': record['height'], 'seed': options.seed,
               'denoising_strength': options.denoise,
               # Forge's own inpaint defaults: blur 4, start from the original pixels, whole picture.
               'mask_blur': 4, 'inpainting_fill': 1, 'inpaint_full_res': False, 'inpainting_mask_invert': 0,
               'save_images': True, 'send_images': True}
    for field, key, kind in (('steps', 'Steps', int), ('cfg_scale', 'CFG scale', float),
                             ('sampler_name', 'Sampler', str), ('scheduler', 'Schedule type', str)):
        if parsed.get(key):
            payload[field] = kind(parsed[key])
    return payload


def next_free(folder, stem):
    target, count = folder / f'{stem}.fixed.png', 1
    while target.exists():
        count += 1
        target = folder / f'{stem}.fixed{count}.png'
    return target


def command_repaint(options):
    folder = Path(options.package).resolve()
    package = read_json(folder / 'notes.json', None)
    if not package:
        print(f'No notes.json in {folder}')
        return 2
    prompts = json.loads(Path(options.prompts).read_text(encoding='utf-8-sig')) if options.prompts else {}
    chosen = [record for record in package['images'] if not options.only or record['name'] in options.only]
    for record in chosen:
        if not record['mask']:
            print(f"Skipped {record['name']}: no spot is drawn (a whole-picture note needs a new prompt instead).")
    jobs = []
    for record in chosen:
        if not record['mask']:
            continue
        payload = repaint_payload(folder, record, prompts.get(record['name'], {}), options)
        if not payload['prompt']:
            print(f"Stopped: {record['name']} carries no prompt. Give one with --prompts.")
            return 2
        jobs.append((record, payload))
    if options.dry_run:
        for record, payload in jobs:
            shown = {key: value for key, value in payload.items() if key not in ('init_images', 'mask')}
            print(f"WOULD REPAINT {record['name']}: {json.dumps(shown, ensure_ascii=False)}")
        return 0
    try:
        if forge_call(options.forge, '/sdapi/v1/progress?skip_current_image=true').get('state', {}).get('job_count', 0) > 0:
            print('Stopped: Forge is busy with another job. Nothing was sent.')
            return 3
        current = forge_call(options.forge, '/sdapi/v1/options')
        if current.get('moss_edit_reference'):
            print('Stopped: Forge has "[MOSS-Image] Enable Reference" on, so it would not repaint from the picture.')
            return 3
        loaded = current.get('sd_model_checkpoint', '')
        for record, _ in jobs:
            made_with = record['parsed'].get('Model', '')
            if made_with and made_with not in loaded and not options.any_model:
                print(f"Stopped: {record['name']} was made with {made_with} but Forge has {loaded} loaded.")
                return 3
        # One request at a time, and never a retry.
        for record, payload in jobs:
            answer = forge_call(options.forge, '/sdapi/v1/img2img', payload)
            place = (folder / record['copy']).parent
            target = next_free(place, Path(record['name']).stem)
            target.write_bytes(base64.b64decode(answer['images'][0].split(',')[-1]))
            infotexts = json.loads(answer.get('info') or '{}').get('infotexts') or []
            if infotexts:
                sidecar(target).write_text(infotexts[0] + '\n', encoding='utf-8')
            print(f"REPAINTED {record['name']} -> {target}", flush=True)
    except (urllib.error.URLError, OSError, KeyError, IndexError, ValueError) as problem:
        print(f'Stopped, not retrying: {problem}')
        return 4
    return 0


def main():
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description='Guyanonymous Inpaint Marker')
    commands = parser.add_subparsers(dest='command', required=True)
    opening = commands.add_parser('open', help='open the marking page')
    opening.add_argument('--session', required=True, help='title of the session the marks go back to')
    opening.add_argument('--deep', action='store_true', help='also look in subfolders')
    opening.add_argument('--returns', help='folder for sent marks (default: InpaintMarker in your home folder)')
    opening.add_argument('--port', type=int, default=0, help='0 picks a free port')
    opening.add_argument('paths', nargs='+', help='pictures or folders of pictures')
    opening.set_defaults(run=command_open)
    painting = commands.add_parser('repaint', help='repaint the marked spots in Forge')
    painting.add_argument('package', help='the returned package folder')
    painting.add_argument('--forge', default='http://127.0.0.1:7860')
    painting.add_argument('--denoise', type=float, default=0.6, help="the MOSS extension's readme suggests about 0.6")
    painting.add_argument('--seed', type=int, default=-1)
    painting.add_argument('--prompts', help='JSON: {"file name": {"prompt": "...", "negative_prompt": "..."}}')
    painting.add_argument('--only', action='append', help='repaint only this file name (repeatable)')
    painting.add_argument('--any-model', action='store_true', help='repaint even if Forge has another model loaded')
    painting.add_argument('--dry-run', action='store_true', help='show what would be sent; send nothing')
    painting.set_defaults(run=command_repaint)
    options = parser.parse_args()
    return options.run(options)


if __name__ == '__main__':
    sys.exit(main())
