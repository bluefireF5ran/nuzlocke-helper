"""The long-lived Node bridge must match one-shot runs and survive a crash."""
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

from bridge import smogon_bridge_client as client


def _request(level=20, move="Solarbeam"):
    mon = {"species": "Bulbasaur", "level": level, "moves": [move, "Self Destruct"]}
    foe = {"species": "Onix", "level": 14, "moves": ["Tackle"]}
    return {"mode": "batch", "generation": 3, "party": [mon], "boss_team": [foe]}


def test_matches_one_shot_process():
    client.clear_bridge_cache()
    served = client.call_smogon_bridge(_request())
    one_shot = subprocess.run([client._NODE_BIN, client.BRIDGE_SCRIPT],
                              input=json.dumps(_request()), capture_output=True,
                              text=True, encoding="utf-8", timeout=30)
    assert served == json.loads(one_shot.stdout)


def test_move_flags_ignore_spelling():
    out = client.call_smogon_bridge(_request())["matchups"]["Bulbasaur"]["Onix_Lv14"]["outgoing"]
    assert out[0]["two_turn"] and out[1]["self_ko"]


def test_restarts_after_the_process_dies():
    client.clear_bridge_cache()
    client.call_smogon_bridge(_request(21))
    client._server._proc.kill()
    client._server._proc.wait()
    assert client.call_smogon_bridge(_request(22))["matchups"]


def test_concurrent_calls_get_their_own_answer():
    client.clear_bridge_cache()

    def level_seen(level):
        result = client.call_smogon_bridge(_request(level))
        return next(t["level"] for t in result["speed_tiers"] if t["side"] == "player")

    with ThreadPoolExecutor(4) as pool:
        assert list(pool.map(level_seen, range(30, 50))) == list(range(30, 50))


def test_same_species_can_be_told_apart():
    req = _request()
    req["party"] = [dict(req["party"][0], key=k) for k in ("Bulbasaur", "Bulbasaur #2")]
    assert set(client.call_smogon_bridge(req)["matchups"]) == {"Bulbasaur", "Bulbasaur #2"}
