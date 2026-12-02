import json
from contextlib import closing
from pathlib import Path

from fragments.intake import register_fragment
from layout.board import create_board, read_board_record
from layout.geometry import Pose
from layout.pins import pin_fragment
from layout.placement import place_fragment
from layout.store import initialize_schema, open_database, write_transaction


SAMPLE_FILE = Path(__file__).resolve().parents[1] / 'samples' / 'boards.json'


def load_seed_boards(db_path: str | Path, sample_path: str | Path = SAMPLE_FILE) -> tuple[str, ...]:
    sample = json.loads(Path(sample_path).read_text(encoding='utf-8'))
    created = []
    with closing(open_database(db_path)) as db:
        initialize_schema(db)
        with write_transaction(db):
            for entry in sample['boards']:
                board_id = entry['id']
                if read_board_record(db, board_id) is not None:
                    continue
                create_board(db, board_id, entry['min_x'], entry['max_x'])
                for fragment in entry['fragments']:
                    _seed_fragment(db, board_id, fragment)
                created.append(board_id)
    return tuple(created)


def _seed_fragment(db, board_id, fragment):
    fragment_id = fragment['id']
    register_fragment(db, board_id, fragment_id, fragment['front'], fragment['back'], fragment['marks'])
    if 'pose' in fragment:
        place_fragment(db, board_id, fragment_id, Pose(**fragment['pose']))
    if fragment.get('fixed', False):
        pin_fragment(db, board_id, fragment_id)
