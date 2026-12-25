"""Helper processes that play the trials of the simulations in parallel.

A trial is plain Python, so threads would not help. The trials are split in chunks
with their own seed: the results do not depend on how many processes there are,
and a chunk that fails in a helper is simply played here.

Run as a module it is one helper: it reads pickled jobs from stdin.
"""

from __future__ import annotations

import atexit
import os
import pickle
import random
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path

import config
from core.game_registry import registry

ROOT = Path(__file__).resolve().parents[3]
CHUNK = 50  # trials
WORTH_IT = 400  # trials; fewer are done before the helpers have started
IDLE_SECONDS = 120
_playing = threading.Lock()  # the random state is shared by the threads


def play(fight, trials, seed):
    """[result] of a chunk of trials, leaving the caller's random state as it was."""
    from analysis.battle.monte_carlo._core import _simulate_one_battle
    with _playing:
        before = random.getstate()
        random.seed(seed)
        try:
            templates = {}
            return [_simulate_one_battle(**fight, move_templates=templates) for _ in range(trials)]
        finally:
            random.setstate(before)


class _Helper:
    def __init__(self):
        self.proc = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-m", "analysis.battle.monte_carlo.pool"], cwd=ROOT,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def play(self, *job):
        pickle.dump(job, self.proc.stdin, pickle.HIGHEST_PROTOCOL)
        self.proc.stdin.flush()
        return pickle.load(self.proc.stdout)

    def close(self):
        self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        with suppress(OSError):  # it may hold a job that the helper never read
            self.proc.stdin.close()


class _Pool:
    def __init__(self):
        self.lock = threading.Lock()
        self.idle, self.timer = [], None

    def _play(self, data, fight, trials, seed):
        """One chunk in a free helper, or in this process if that fails."""
        with self.lock:
            helper = self.idle.pop() if self.idle else None
        try:
            helper = helper or _Helper()
            results = helper.play(*data, pickle.dumps(fight, pickle.HIGHEST_PROTOCOL), trials, seed)
        except (OSError, EOFError, pickle.PickleError):
            results = None
        if results is None:
            if helper:
                helper.close()
            return play(fight, trials, seed)
        with self.lock:
            self.idle.append(helper)
        return results

    def run(self, chunks, workers):
        if self.timer:
            self.timer.cancel()
        data = (registry.game_id, id(registry.species()))  # a reload makes new objects
        with ThreadPoolExecutor(workers) as threads:
            results = list(threads.map(lambda chunk: self._play(data, *chunk), chunks))
        self.timer = threading.Timer(IDLE_SECONDS, self.close)
        self.timer.daemon = True
        self.timer.start()
        return results

    def close(self):
        with self.lock:
            helpers, self.idle = self.idle, []
        for helper in helpers:
            helper.close()


_pool = _Pool()
atexit.register(_pool.close)


def play_fights(fights):
    """[[result of each trial] of each (fight, trials)]."""
    chunks, owner = [], []
    for index, (fight, trials) in enumerate(fights):
        for start in range(0, trials, CHUNK):
            chunks.append((fight, min(CHUNK, trials - start), random.getrandbits(64)))
            owner.append(index)
    workers = min(config.SIMULATION_WORKERS, len(chunks))
    if workers > 1 and (_pool.idle or sum(c[1] for c in chunks) >= WORTH_IT):
        played = _pool.run(chunks, workers)
    else:
        played = [play(*chunk) for chunk in chunks]
    results = [[] for _ in fights]
    for index, part in zip(owner, played):
        results[index] += part
    return results


def _serve():
    from core.game_logic import reload_game
    source, out = sys.stdin.buffer, os.fdopen(os.dup(sys.stdout.fileno()), "wb")
    sys.stdout = sys.stderr  # a stray print must not mix with the results
    loaded = None
    while True:
        try:
            game, version, fight, trials, seed = pickle.load(source)
        except EOFError:
            return
        try:
            if loaded != (game, version):
                reload_game(game)
                loaded = game, version
            results = play(pickle.loads(fight), trials, seed)
        except Exception:
            results = None  # played again, and reported, by the main process
        pickle.dump(results, out, pickle.HIGHEST_PROTOCOL)
        out.flush()


if __name__ == "__main__":
    _serve()
