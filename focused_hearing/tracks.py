"""Calls often send each speaker as a separate sound. When they do, the chosen person needs no model and no delay: play
their stream alone. The voice read from the lips says which stream is theirs, and goes on checking, because calls hand
the same few streams to whoever is talking."""
import numpy as np

ACTIVE = 0.003          # quieter than this is silence
SAME, OTHER = 0.6, 0.3  # how alike the lips' voice and a stream are when they are, or are not, the same person
AHEAD = 0.2             # how far the best stream must be ahead of the next
SURE, GONE = 2, 3       # times in a row before we act; silencing the chosen person by mistake is the worse error


def alike(a, b):
    return abs(float(a @ b)) / (float(np.linalg.norm(a) * np.linalg.norm(b)) + 1e-9)


class Tracks:
    """`mine` is None while we cannot tell (play the lips' voice instead), a stream's number when it is theirs, and
    NOBODY when the streams are separate but none is theirs at the moment."""
    NOBODY = -1

    def __init__(self):
        self.apart, self.mine, self.votes = False, None, []

    def choose(self):
        self.mine, self.votes = None, []

    def look(self, streams):
        """streams: {number: sound}. Two that sound at once and are not alike prove that this call keeps people apart."""
        loud = [x for x in streams.values() if np.sqrt((x ** 2).mean()) > ACTIVE]
        if not self.apart:
            self.apart = any(alike(a, b) < OTHER for n, a in enumerate(loud) for b in loud[n + 1:])
        return self.apart

    def judge(self, voice, streams):
        """voice: what the lip model made of the same moment. -> True when `mine` changed"""
        if not self.look(streams):
            return False
        level = lambda x: float(np.sqrt((x ** 2).mean()))
        loud = {k: x for k, x in streams.items() if level(x) > ACTIVE}
        scores = sorted(((alike(voice, x), k) for k, x in loud.items()), reverse=True)
        vote = None
        if scores and scores[0][0] > SAME and level(voice) > 0.25 * level(loud[scores[0][1]]) \
                and (len(scores) == 1 or scores[0][0] - scores[1][0] > AHEAD):
            vote = scores[0][1]
        elif self.mine in loud and next(s for s, k in scores if k == self.mine) < OTHER:
            vote = self.NOBODY                                   # someone else is talking in what was their stream
        if vote is None or vote == self.mine:
            self.votes = []
            return False
        enough = GONE if vote == self.NOBODY else SURE
        self.votes = (self.votes + [vote])[-enough:]
        if self.votes != [vote] * enough:
            return False
        self.mine, self.votes = vote, []
        return True
