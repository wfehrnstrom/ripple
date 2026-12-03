from enum import Enum

class MatchType(Enum):
    NO_MATCH = 0
    FUZZY_ARTIST_AND_TITLE = 1
    METADATA_ARTIST_AND_TITLE = 2

class TrackMatch:
    match_type: MatchType
    matching: tuple
    match_score: float # A normalized score between 0.0 (No match) and 1.0 (Identical match)

    def __init__(self):
        self.match_type = MatchType.NO_MATCH

    def found(self):
        return self.match_type != MatchType.NO_MATCH

    def is_fuzzy(self):
        return self.match_type == MatchType.FUZZY_ARTIST_AND_TITLE

    def better_than(self, m2):
        if not (self.found() and self.matching is not None):
            return False
        if not m2.found() or m2.matching is None:
            return True
        cross_match_first_track = self.matching[0].matches(m2.matching[0])
        cross_match_second_track = self.matching[1].matches(m2.matching[1])
        if not cross_match_first_track.found() or not cross_match_second_track.found():
            return False
        return self.match_type.value > m2.match_type.value

    @staticmethod
    def exact_match_artist_and_title(t1, t2):
        tmatch = TrackMatch()
        tmatch.match_type = MatchType.METADATA_ARTIST_AND_TITLE
        tmatch.matching = (t1, t2)
        return tmatch

    @staticmethod
    def fuzzy_match_artist_and_title(t1, t2, match_score):
        tmatch = TrackMatch()
        tmatch.match_type = MatchType.FUZZY_ARTIST_AND_TITLE
        tmatch.matching = (t1, t2)
        tmatch.match_score = match_score
        return tmatch

    @staticmethod
    def no_match():
        return TrackMatch()