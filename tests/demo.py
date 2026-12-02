from pathlib import Path
from tempfile import TemporaryDirectory

from layout.seed import load_seed_boards
from tests.support import MIRROR_SEAM, OLD_SEAM, ROTATED, option, running_board


def expect(response, status):
    if response.status != status:
        raise RuntimeError(f'Expected HTTP {status}, got {response.status}: {response.body.decode()}')
    return response


def main():
    with TemporaryDirectory() as directory:
        path = Path(directory) / 'demo.sqlite3'
        print('已装载样例板', ', '.join(load_seed_boards(path)))
        with running_board(path) as browser:
            initial = expect(browser.issue(), 201)
            expect(browser.join(('B', 'old'), ('C', 'old')), 200)
            mirror = browser.form(view='mirror')
            browser.form(view='front')
            hold = option(mirror, 'hold', 'A', point=(12, 13))
            attach = option(mirror, 'attach', 'B', point=(10, 5))
            result = expect(browser.submit_join(mirror, hold, attach), 200).page()
            if result.confirmed != MIRROR_SEAM or result.poses != ROTATED:
                raise RuntimeError(f'镜像确认结果异常：{result.confirmed}, {result.poses}')
            proof = expect(browser.submit(result.forms['proof-form']), 201)
            issued = proof.page()
            if issued.seams != [OLD_SEAM, MIRROR_SEAM] or issued.poses != result.poses:
                raise RuntimeError('新底稿与正式确认结果不同。')
            old = expect(browser.request(initial.headers['Location']), 200)
            if old.body != initial.body:
                raise RuntimeError('旧号重领内容发生变化。')
            print(f'保留的镜像页接合 {result.confirmed[1]}.{result.confirmed[2]} 与 '
                  f'{result.confirmed[3]}.{result.confirmed[4]}')
            for fragment, (x, y, angle, fixed) in issued.poses.items():
                print(f'{fragment} ({x},{y})，逆时针 {angle}°' + ('，固定' if fixed else ''))
            print(f'已签发 {proof.headers["Location"]}，共 {len(issued.seams)} 道接缝。')
            print(f'重领 {initial.headers["Location"]} 与首次签发逐字节相同。')


if __name__ == '__main__':
    main()
