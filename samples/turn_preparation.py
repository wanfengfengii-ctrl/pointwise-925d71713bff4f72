from pathlib import Path
from tempfile import TemporaryDirectory

from layout.seed import load_seed_boards
from tests.support import running_board


BOARD = "turn-bench"
SAMPLE = Path(__file__).with_name("half_turn.json")


def expect(response, status):
    if response.status != status:
        raise RuntimeError(f"HTTP {response.status}，应为 {status}：{response.body.decode()}")
    return response


def main():
    with TemporaryDirectory() as directory:
        database = Path(directory) / "turn.sqlite3"
        if load_seed_boards(database, SAMPLE) != (BOARD,):
            raise RuntimeError("转位样例板未装载。")
        with running_board(database) as browser:
            index = expect(browser.request("/"), 200)
            if b"/boards/turn-bench" not in index.body:
                raise RuntimeError("工作板目录未显示样例板。")
            joined = expect(browser.join(("B", "edge"), ("C", "edge"), board=BOARD), 200).page()
            if joined.seams != [[1, "B", "edge", "C", "edge"]]:
                raise RuntimeError("样例板的起始接缝不符。")
            if joined.poses != {
                "A": [0, 0, 0, True], "B": [0, 0, 0, False],
                "C": [2, 0, 0, False], "D": [6, 0, 0, False],
            }:
                raise RuntimeError("接缝确认改变了样例的起始摆位。")
            issued = expect(browser.issue(BOARD), 201)
            if issued.page().poses != joined.poses or issued.page().seams != joined.seams:
                raise RuntimeError("底稿与样例板正式截面不符。")
        with running_board(database) as browser:
            restored = expect(browser.request(issued.headers["Location"]), 200)
            if restored.body != issued.body:
                raise RuntimeError("重开后取回的底稿发生变化。")
        print("准备板的正式接缝", joined.seams)
        for fragment, pose in joined.poses.items():
            print(fragment, pose)
        print("取回覆膜底稿", issued.headers["Location"])


if __name__ == "__main__":
    main()
