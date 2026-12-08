#!/usr/bin/env python3
"""Local Buffer CLI tests: python skills/kp-video/scripts/test_buffer_publish.py."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.request

import connect
import buffer_api
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SCRIPT = Path(__file__).with_name('publish.py')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, body, code=200, headers=None):
        raw = json.dumps(body).encode()
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, str(v))
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        state = self.server.state
        if self.path.startswith('/buffer-uploads/uploads'):
            state['uploads'] += 1
            state['offset'] = len(raw)
            self.send_json({}, 201, {'Location': '/buffer-uploads/uploads/upload1', 'Upload-Offset': len(raw)})
            return
        if self.path != '/buffer':
            self.send_json({'error': 'unexpected URL'}, 400)
            return
        if self.headers.get('Authorization') == 'Bearer rate-test-key':
            self.send_json({}, 429, {'Retry-After': '17'})
            return
        if self.headers.get('Authorization') == 'Bearer invalid-test-key':
            self.send_json({}, 401)
            return
        self.server.queries.append(raw.decode())
        req = json.loads(raw)
        query, variables = req['query'], req.get('variables') or {}
        if 'createPost' in query:
            inp = variables.get('input') or {}
            state['creates'].append(inp)
            if inp.get('channelId') == state['fail_channel']:
                self.send_json({'data': {'createPost': {'message': 'mock channel error'}}})
            else:
                self.send_json({'data': {'createPost': {'post': {'id': 'post-' + inp.get('channelId', 'unknown'), 'text': inp.get('text'), 'dueAt': None}}}})
        elif 'organizations' in query:
            self.send_json({'data': {'account': {'id': 'account1', 'organizations': [{'id': 'org1'}]}}})
        elif 'channels' in query:
            channels = [
                {'id': 'ig1', 'service': 'instagram', 'type': 'profile', 'name': 'Personal Instagram'},
                {'id': 'yt1', 'service': 'youtube', 'type': 'channel', 'name': 'Channel YouTube'},
                {'id': 'tt1', 'service': 'tiktok', 'type': 'profile', 'name': 'TikTok'},
            ]
            if state.get('youtube_only'):
                channels = [c for c in channels if c['service'] == 'youtube']
            self.send_json({'data': {'channels': channels}})
        elif 'assets' in query:
            state['polls'] = state.get('polls', 0) + 1
            self.send_json({'data': {'assets': {'edges': [{'node': {'id': 'asset1', 'status': 'ready'}}]}}})
        elif 'post(' in query or 'post (' in query:
            self.send_json({'data': {'post': {'id': 'post1', 'status': 'sent', 'notificationStatus': None, 'externalLink': 'https://example.test/post1'}}})
        else:
            self.send_json({'errors': [{'message': 'unexpected query'}]})

    def do_PATCH(self):
        state = self.server.state
        raw = self.rfile.read(int(self.headers.get('Content-Length', 0)))
        assert self.headers.get('Tus-Resumable') == '1.0.0'
        assert int(self.headers['Upload-Offset']) == state['offset']
        state['offset'] += len(raw)
        state['patches'] += 1
        self.send_json({'id': 'asset1', 'status': state.get('upload_status', 'ready')}, 200, {'Upload-Offset': state['offset']})


class BufferFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='kp-buffer-')
        self.folder = Path(self.tmp.name) / '\u0420\u043e\u043b\u0438\u043a with spaces'
        (self.folder / 'publish').mkdir(parents=True)
        # moov-first container avoids requiring ffmpeg; ffprobe failure is supported.
        (self.folder / '\u0432\u0438\u0434\u0435\u043e.mp4').write_bytes(b'\0\0\0\x08moov' + b'test-video')
        self.post = {'file': '\u0432\u0438\u0434\u0435\u043e.mp4', 'youtube': {'title': '\u0422\u0435\u0441\u0442 #shorts', 'description': '\u0422\u0435\u043a\u0441\u0442'},
                     'instagram': {'caption': '\u0422\u0435\u043a\u0441\u0442'}, 'tiktok': {'caption': '\u0422\u0435\u043a\u0441\u0442'}}
        self.save_post()
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.srv.state = {'uploads': 0, 'patches': 0, 'offset': 0, 'creates': [], 'fail_channel': None}
        self.srv.queries = []
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(('BUFFER_', 'YOUTUBE_', 'TIKTOK_', 'INSTAGRAM_', 'TELEGRAM_', 'KP_'))}
        self.env.update(KP_HOME=str(Path(self.tmp.name) / 'home'),
                        KP_PUBLISH_BASE=f'http://127.0.0.1:{self.srv.server_port}',
                        BUFFER_API_KEY='mock-key', PYTHONIOENCODING='utf-8')

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def save_post(self):
        (self.folder / 'publish/post.json').write_text(json.dumps(self.post, ensure_ascii=False), encoding='utf-8')

    def cli(self, *args, expected=0):
        result = subprocess.run([sys.executable, str(SCRIPT), *args], env=self.env, cwd=self.tmp.name,
                                capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout

    def run_post(self, *args, expected=0):
        return self.cli('post', '--folder', str(self.folder), *args, expected=expected)

    def test_whole_flow(self):
        status = self.cli('status')
        self.assertNotIn('Telegram', status)
        self.assertIn('ig1', status)
        self.assertIn('yt1', status)
        preview = self.run_post()
        self.assertIn('Buffer', preview)
        self.assertIn('Creator', preview)
        self.assertIn('\u043d\u0430\u043f\u043e\u043c\u0438\u043d\u0430\u043d\u0438\u0435', preview)
        self.assertEqual(self.srv.state['uploads'], 0)
        self.assertEqual(self.srv.state['creates'], [])
        self.run_post('--go')
        self.assertEqual(self.srv.state['uploads'], 1)
        self.assertEqual(self.srv.state['patches'], 1)
        creates = self.srv.state['creates']
        self.assertEqual(len(creates), 3)
        self.assertEqual({c['mode'] for c in creates}, {'shareNow'})
        ig = next(c for c in creates if c['channelId'] == 'ig1')
        self.assertEqual(ig['schedulingType'], 'notification')
        self.assertEqual(ig['metadata']['instagram']['type'], 'reel')
        self.run_post('--go')
        self.assertEqual(len(creates), 3)
        checked = self.cli('check', '--folder', str(self.folder))
        self.assertIn('https://example.test/post1', checked)
        log = json.loads((self.folder / 'publish/log.json').read_text(encoding='utf-8'))
        self.assertTrue(all(e['status'] == 'published' and e['url'] == 'https://example.test/post1' for e in log))
        self.run_post('--go')
        self.assertEqual(len(creates), 3)
        self.run_post('--go', '--again')
        self.assertEqual(len(creates), 6)

    def test_status_missing_buffer_channels(self):
        self.srv.state['youtube_only'] = True
        status = self.cli('status', expected=2)
        self.assertIn('YouTube Shorts: канал в Buffer подключён', status)
        for title in ('Instagram Reels', 'TikTok'):
            self.assertIn(title + ': подключите канал в Buffer: https://publish.buffer.com', status)
        for forbidden in ('INSTAGRAM_ACCESS_TOKEN', 'TIKTOK_CLIENT_KEY', 'Telegram', 'login tiktok'):
            self.assertNotIn(forbidden, status)
        self.assertEqual(self.srv.state['creates'], [])
        self.post['instagram']['via'] = 'direct'
        self.save_post()
        explicit = self.cli('status', '--folder', str(self.folder), expected=2)
        self.assertIn('INSTAGRAM_ACCESS_TOKEN', explicit)
        self.assertNotIn('TIKTOK_CLIENT_KEY', explicit)

    def test_channel_failure_does_not_stop_others(self):
        self.srv.state['fail_channel'] = 'yt1'
        self.run_post('--go', expected=5)
        log = json.loads((self.folder / 'publish/log.json').read_text(encoding='utf-8'))
        self.assertEqual(len(log), 3)
        self.assertEqual(next(e for e in log if e['platform'] == 'youtube')['status'], 'failed')
        self.assertTrue(all(e['status'] != 'failed' for e in log if e['platform'] != 'youtube'))
        self.assertEqual(self.srv.state['uploads'], 1)

    def test_upload_processing_and_rate_limit(self):
        self.srv.state['upload_status'] = 'processing'
        with patch.dict(os.environ, self.env), patch.object(buffer_api.time, 'sleep') as sleep:
            client = buffer_api.BufferClient('mock-key')
            asset = client.upload(self.folder / self.post['file'], 'org1')
            self.assertEqual(asset, 'asset1')
            self.assertEqual(self.srv.state['polls'], 1)
            sleep.assert_called_once()
            with self.assertRaises(buffer_api.BufferError) as error:
                buffer_api.BufferClient('rate-test-key').channels()
            self.assertIn('429', str(error.exception))
            self.assertIn('17', str(error.exception))

    def test_connect_recognizes_401(self):
        real_urlopen = urllib.request.urlopen
        captured = []

        def local_urlopen(req, **kwargs):
            captured.append(json.loads(req.data))
            req.full_url = self.env['KP_PUBLISH_BASE'] + '/buffer'
            return real_urlopen(req, **kwargs)

        with patch.object(connect.urllib.request, 'urlopen', side_effect=local_urlopen):
            ok, message = connect.check('BUFFER_API_KEY', 'invalid-test-key')
        self.assertFalse(ok)
        self.assertIn('401', message)
        self.assertNotIn('invalid-test-key', message)
        self.assertIn('account', captured[0]['query'])
        self.assertEqual(self.srv.state['creates'], [])

    def test_telegram_requires_explicit_selection(self):
        self.post['telegram'] = {'caption': 'Telegram caption'}
        self.save_post()
        preview = self.run_post()
        self.assertNotIn('TELEGRAM_BOT_TOKEN', preview)
        self.run_post('--go')
        self.assertEqual(len(self.srv.state['creates']), 3)
        self.assertEqual({c['channelId'] for c in self.srv.state['creates']}, {'yt1', 'ig1', 'tt1'})
        explicit = self.run_post('--to', 'telegram', expected=2)
        self.assertIn('TELEGRAM_BOT_TOKEN', explicit)
        self.assertEqual(len(self.srv.state['creates']), 3)

    def test_explicit_direct_avoids_buffer(self):
        self.post = {'file': '\u0432\u0438\u0434\u0435\u043e.mp4', 'youtube': {'via': 'direct', 'title': '\u0422\u0435\u0441\u0442'}}
        self.save_post()
        self.run_post(expected=2)
        self.assertEqual(self.srv.queries, [])
        self.assertEqual(self.srv.state['uploads'], 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
