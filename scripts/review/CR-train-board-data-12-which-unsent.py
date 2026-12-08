"""CR-train-board-data-12: list which documents `artifact status` counts as unsent in this session, and why (actor of
their last changes). Run from the repo: python3 -I scripts/review/CR-train-board-data-12-which-unsent.py"""
import os, sys
sys.path.insert(0, os.path.join(os.getcwd(), "scripts"))
import kit
url = kit.local_board_url(); tok = kit._config_sync._resolve_board_token(None)
st = kit._art_state(); mine = set(st.get("written_here") or [])
print("me:", kit._config_sync.session_actor(), "| seen_seq:", st.get("seen_seq"), "| partial:", st.get("partial"))
print("written_here:", sorted(mine))
for coll in kit.ART_COLLS:
    for row in kit._config_sync._board_request(url, "db/%s" % coll, token=tok).get("docs") or []:
        did = row["id"]; base = kit._read_json(kit._base_path(coll, did)); data = row.get("data") or {}
        if not kit._in_read_scope(st, coll, did, data):
            continue
        if kit._counts_as_changed(coll, did, base, data, mine):
            print("UNSENT", coll, did, "base" if base is not None else "no-base")
