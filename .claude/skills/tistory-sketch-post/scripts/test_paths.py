"""저장소에 기록된 철자로 검사한다. macOS에서도 대소문자 오타를 잡아야 한다."""
import json
from pathlib import Path, PurePosixPath
import re
import runpy
import subprocess
import unittest
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[4]
UPLOADER = runpy.run_path(str(ROOT / '.claude/skills/tistory-sketch-post/assets/tistory-upload.py'))


class RepositoryPaths(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        files = subprocess.check_output(['git', 'ls-files', '-z', 'posts', 'labs'], cwd=ROOT)
        cls.files = set(files.decode().split('\0')) - {''}
        cls.dirs = {p for name in cls.files for p in PurePosixPath(name).parents if p.parts}

    def test_directory_names(self):
        # Java 리소스의 META-INF는 런타임이 찾는 표준 이름이다.
        invalid = [str(p) for p in self.dirs if p.parts[-2:] != ('resources', 'META-INF')
                   and not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', p.name)]
        self.assertEqual([], sorted(invalid))

    def test_archive_only_at_posts_root(self):
        for name in ('archive', '_archive'):
            self.assertTrue(UPLOADER['archived'](ROOT / 'posts' / name / 'a/01.html'))
        self.assertFalse(UPLOADER['archived'](ROOT / 'posts/topic/archive/01.html'))

    def test_publication_paths(self):
        series = json.loads((ROOT / 'tistory-series.json').read_text())
        manifest = json.loads((ROOT / 'tistory-manifest.json').read_text())
        for key in series:
            self.assertIn(PurePosixPath(key), self.dirs, key)
        for key in manifest:
            self.assertTrue(key in self.files, key)
            self.assertFalse(UPLOADER['archived'](ROOT / key), key)
            self.assertIn(str(PurePosixPath(key).parent), series, key)

    def test_main_images(self):
        pattern = re.compile(r'https://(?:raw\.githubusercontent\.com/DDINGJOO/Platform-study/main/'
                             r'|cdn\.jsdelivr\.net/gh/DDINGJOO/Platform-study@main/)'
                             r'(posts/[^"\s<>\x27?#]+)')
        for path in UPLOADER['post_files']():
            for image in pattern.findall(path.read_text(encoding='utf-8')):
                self.assertTrue(unquote(image) in self.files, f'{path.name} → {image}')

    def test_pinned_images(self):
        # 디렉터리가 이동해도 고정한 URL은 해당 커밋의 정확한 경로에서 열려야 한다.
        if subprocess.check_output(['git', 'rev-parse', '--is-shallow-repository'], cwd=ROOT).strip() == b'true':
            self.skipTest('고정 이미지 검사는 저장소 전체 이력이 필요합니다.')
        pattern = re.compile(r'https://raw\.githubusercontent\.com/DDINGJOO/Platform-study/'
                             r'([0-9a-f]{40})/(posts/[^"\s<>\x27?#]+\.png)')
        trees = {}
        for path in UPLOADER['post_files']():
            for commit, image in pattern.findall(path.read_text(encoding='utf-8')):
                if commit not in trees:
                    files = subprocess.check_output(
                        ['git', 'ls-tree', '-rz', '--name-only', commit, 'posts'], cwd=ROOT)
                    trees[commit] = set(files.decode().split('\0'))
                self.assertTrue(unquote(image) in trees[commit], f'{path.name} → {commit}/{image}')


if __name__ == '__main__':
    unittest.main()
