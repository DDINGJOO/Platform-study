"""공개 목차는 시리즈 안에서만, 현재 글을 기준으로 거슬러 올라간다."""
from pathlib import Path
import re
import runpy
import tempfile
import unittest


UPLOAD = Path(__file__).resolve().parents[1] / 'assets' / 'tistory-upload.py'


class SeriesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.uploader = runpy.run_path(str(UPLOAD))
        self.link = self.uploader['link_series']
        self.link.__globals__.update(ROOT=self.root, SRC=self.root / 'posts')
        self.manifest = {}
        self.files = []

    def post(self, name, post_id, label, visibility='public'):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            '앞 문단\n<div class="obsv-series">\n  <div class="obsv-st">읽기</div>\n'
            '  <a href="/wrong">이미 적힌 글</a><br>\n'
            f'  <b>{label}</b> &larr; 지금 이 글<br>\n  다음 편\n</div>\n뒤 문단',
            encoding='utf-8')
        self.files.insert(0, path)
        if visibility:
            self.manifest[name] = {'id': str(post_id), 'visibility': visibility}
        return path

    def render(self, path):
        return self.link(path, path.read_text(encoding='utf-8'), self.manifest, self.files)

    def test_first_and_second(self):
        first = self.post('read/01_old.html', 33, '첫 제목')
        second = self.post('read/02_new.html', 11, '둘째 제목')
        self.assertEqual('앞 문단\n<div class="obsv-series">\n  <div class="obsv-st">읽기</div>\n'
                         '  <b>첫 제목</b> &larr; 지금 이 글\n</div>\n뒤 문단', self.render(first))
        output = self.render(second)
        self.assertIn('/33" style="color:inherit">첫 제목</a><br>', output)
        self.assertNotIn('다음 편', output)
        self.assertEqual(output, self.link(second, output, self.manifest, self.files))

    def test_numbered_order_across_gaps_and_practices(self):
        for n in range(1, 7):
            self.post(f'a/{n:02d}_title.html', 100 - n, f'{n}편')
        self.post('a/06a_practice.html', 50, '실습-1')
        self.post('a/07_private.html', 51, '비공개', 'private')
        self.post('a/08_wait.html', None, '미발행', None)
        self.post('b/09_different.html', 52, '다른 시리즈')
        current = self.post('a/100_final.html', 20, '지금')
        self.post('a/101_future.html', 21, '다음')
        out = self.render(current)
        self.assertEqual(['97', '96', '95', '94', '50'], re.findall(r'/([0-9]+)"', out))
        self.assertTrue(out.endswith('실습-1</a><br>\n  <b>지금</b> &larr; 지금 이 글\n</div>\n뒤 문단'))

    def test_no_box_or_missing_current(self):
        path = self.post('topic/01_first.html', 8, '현재')
        self.assertEqual('본문', self.link(path, '본문', self.manifest, self.files))
        with self.assertRaises(ValueError):
            self.link(path, path.read_text().replace('지금 이 글', ''), self.manifest, self.files)

    def test_new_post_only_links_public_predecessors(self):
        self.post('topic/01_first.html', 5, '게시됨')
        self.post('topic/02_draft.html', 6, '아직', 'private')
        new = self.post('topic/03_new.html', None, '초안', None)
        self.assertEqual(['5'], re.findall(r'/([0-9]+)"', self.render(new)))

    def test_repeated_sync_after_private_save_and_old_private_rename(self):
        path = self.post('posts/topic/01_first.html', None, '제목', None)
        key = 'posts/topic/01_first.html'
        body = self.render(path)
        self.manifest[key] = {'id': '10', 'visibility': 'private',
                              'sha256': self.uploader['sha'](body)}
        self.assertEqual(body, self.render(path))
        old = self.uploader['_legacy_series'](path, path.read_text(), self.manifest)
        self.assertNotEqual(old, body)
        self.manifest[key]['sha256'] = self.uploader['sha'](old)
        self.assertEqual(old, self.render(path))
        self.manifest[key]['visibility'] = 'public'
        self.assertEqual(body, self.render(path))
        self.manifest[key]['visibility'] = 'private'
        renamed = path.rename(path.with_name('01_renamed.html'))
        self.link.__globals__.update(order_key=lambda files: {renamed: 0})
        rows = self.uploader['plan']({}, self.manifest)
        self.assertEqual([('rename', renamed, key)], [(r[0], r[1], r[4][0]) for r in rows])

    def test_renamed_public_article_is_not_new_or_a_reason_to_publish_private_sibling(self):
        first = self.post('posts/r/01_sample.html', 81, '시작', 'private')
        second = self.post('posts/r/02_2편 - subject.html', 82, '끝')
        first.write_text(first.read_text().replace('다음 편', '2편. subject'))
        for path in (first, second):
            key = path.relative_to(self.root).as_posix()
            body = self.uploader['_legacy_series'](path, path.read_text(), self.manifest)
            if path == first:
                self.assertIn('/82"', body)
            self.manifest[key].update(sha256=self.uploader['sha'](body),
                                      title=self.uploader['title_of'](path, {}),
                                      category=self.uploader['category_of'](path, {}), tags=[])
        renamed = second.rename(second.with_name('02_changed.html'))
        self.link.__globals__.update(order_key=lambda files: {first: 0, renamed: 1})
        rows = self.uploader['plan']({}, self.manifest)
        self.assertEqual([('rename', renamed)], [(r[0], r[1]) for r in rows])

    def test_publication_or_withdrawal_changes_only_later_links(self):
        first = self.post('topic/01_first.html', 22, '첫 글')
        self.post('topic/02_middle.html', 23, '중간 글', 'private')
        last = self.post('topic/03_last.html', 24, '끝 글')
        original = self.render(first)
        before = self.render(last)
        self.manifest['topic/02_middle.html']['visibility'] = 'public'
        self.assertEqual(original, self.render(first))
        self.assertIn('/23"', self.render(last))
        self.manifest['topic/02_middle.html']['visibility'] = 'protected'
        self.assertEqual(before, self.render(last))


if __name__ == '__main__':
    unittest.main()
