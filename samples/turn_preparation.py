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


def preview(browser, frame):
    return expect(browser.json_post(BOARD, "turns/preview", {
        "fixed_mark": ["A", "pivot"], "moving_mark": ["B", "pivot"], "frame": frame,
    }), 200)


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
            blocked = preview(browser, [[1, 1], [3, 3]]).json()
            if blocked["directions"]["counterclockwise"]["available"]:
                raise RuntimeError("压框应挡逆时针方向。")
            if not blocked["directions"]["clockwise"]["available"]:
                raise RuntimeError("顺时针方向应净空。")
            turn = expect(browser.json_post(BOARD, "turns", {"basis": blocked["basis"]}), 201).json()
            refused = browser.request(
                f"/boards/{BOARD}/turns/{turn['turn_id']}/complete", method="POST",
                data=b'{"direction":"counterclockwise"}', content_type="application/json",
            )
            if refused.status != 409:
                raise RuntimeError("许可外的实转未被挡回 409。")
            done = expect(browser.request(
                f"/boards/{BOARD}/turns/{turn['turn_id']}/complete", method="POST",
                data=b'{"direction":"clockwise"}', content_type="application/json",
            ), 200).json()
            poses = {entry["fragment_id"]: entry["pose"] for entry in done["turned_poses"]}
            if poses["C"] != {"x": -2, "y": 0, "angle": 180}:
                raise RuntimeError("顺时针半转后 C 的落位不符。")
            proof = expect(browser.issue(BOARD), 201)
            if f'data-turn="{turn["turn_id"]}"' not in proof.body.decode():
                raise RuntimeError("新底稿没有记录最近一笔实转依据。")
            state = browser.state(BOARD)
            if [row["sequence"] for row in state["seams"]] != [1]:
                raise RuntimeError("半转改变了原有接缝。")
        print("准备板的正式接缝", joined.seams)
        for fragment, pose in joined.poses.items():
            print(fragment, pose)
        print("取回覆膜底稿", issued.headers["Location"])
        print("半转预览", {key: value["available"] for key, value in blocked["directions"].items()})
        print("实转方向", done["actual_direction"], "转后落位", poses)
        print("转后新底稿", proof.headers["Location"])


if __name__ == "__main__":
    main()
