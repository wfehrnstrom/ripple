import pickle

from datetime import time
from hashlib import shake_128
from Levenshtein import ratio
from typing import Optional
from pyrekordbox.masterdb.models import DjmdContent as RbTrack

from ripple.models.artist import Artist
from ripple.models.match import TrackMatch
from ripple.models.streaming_service import StreamingService
from ripple.models.dj_service import DjService


class DbBindingError(Exception):
    def __init__(self, message):
        self.message = message

class Track:
    """
    Convenience Object for holding track attributes used by rekordbox and track sources that interoperate with it (e.g. Tidal, Soundcloud, etc.)

    A track object can be referred to by multiple IDs if it has been sourced from different locations. At a minimum, a rekordbox (RB) ID must be assigned to the track in order to write it into the database.
    """

    # unique ID for the track as maintained in the ripple database.
    id: str
    schema_version: str = "1.0.0"
    # A dictionary that maps between streaming service IDs and the track's unique ID for that
    # streaming service.
    streaming_ids: Optional[dict]
    streaming_urls: Optional[dict]
    title: str
    duration: int
    artist: Artist
    filepath: Optional[str]
    filename: Optional[str]
    explicit: bool = False
    last_modified_time: time
    imported_to_collection_time: time
    rb_id: Optional[str]
    rb_artist_id: Optional[str]
    rb_album_id: Optional[str]
    rb_hot_cue_ids: Optional[set[str]]
    rb_mem_cue_ids: Optional[set[str]]
    streaming_url: Optional[str]
    streaming_service: Optional[StreamingService]
    streaming_id: Optional[str]
    user_tags: Optional[set]
    user_attributes: Optional[dict]
    bitrate_kbps: int
    bpm: int
    key: Optional[str]
    isrc: Optional[str]
    collection_track_refs: dict
    match_strategies: list  = ['matches_name_and_artist', 'matches_fuzzy'] # List of matching str function names to call, ordered by match precedence

    # Constants
    TIDAL_INCLUDE_ARTISTS = "artists"
    TIDAL_INCLUDE_TRACKS = "tracks"

    INCLUDE_KEYS = {TIDAL_INCLUDE_ARTISTS, TIDAL_INCLUDE_TRACKS}
    FUZZY_SIMILARITY_SCORE_CUTOFF = 0.8

    def __init__(self, name="", artist_name=""):
        if artist_name:
            self.artist = Artist(artist_name)
        else:
            self.artist = None
        self.title = name

    @staticmethod
    def _get_streaming_filename_for_track(streaming_service, streaming_id):
        # TODO: If we end up supporting more streaming platforms, we will need to change the format of filenameL depending on the streaming service.
        if streaming_service is not None and streaming_id is not None:
            return f"{streaming_service.value}:tracks:{streaming_id}"

    @staticmethod
    def from_tidal_track(track_data, includes_data_dict):
        """
        Convert from TIDAL's TrackResourceObject to simple custom object to facilitate adapting between tidal
        and rekordbox representations.
        """
        t = Track()

        attributes = track_data.attributes
        external_links = attributes.external_links

        t.streaming_url = None
        for external_link in external_links:
            if (
                external_link
                and external_link.meta
                and external_link.meta.type == "TIDAL_SHARING"
            ):
                t.streaming_url = external_link.href

        # Set Streaming/Provenance related attributes
        t.streaming_service = StreamingService.TIDAL

        if t.streaming_url:
            t.streaming_urls = {t.streaming_service: t.streaming_url}

        t.streaming_id = track_data.id
        t.filename = Track._get_streaming_filename_for_track(
            t.streaming_service, t.streaming_id
        )

        # Core attributes describing the track itself.
        if attributes is not None:
            t.title = attributes.title
            t.bpm = attributes.bpm
            t.key = attributes.key
            t.isrc = attributes.isrc
            t.duration = attributes.duration
            t.explicit = attributes.explicit

        if includes_data_dict and includes_data_dict[Track.TIDAL_INCLUDE_ARTISTS]:
            artist_data = includes_data_dict[Track.TIDAL_INCLUDE_ARTISTS][0]
            if artist_data and artist_data.attributes:
                t.artist = Artist(artist_data.attributes.name)

        t.id = t.get_hash_id()

        return t

    def get_hash_id(self):
        """
        The hash ID of a track is based on a few select attributes that are meant to prove song equality. If two hashes of a song are equal, they should be considered equivalent tracks by ripple.
        """
        hash_input = pickle.dumps(
            f"{self.title}{self.artist}{self.duration}{self.bpm}{self.key}{self.isrc}"
        )
        hash = shake_128(hash_input, usedforsecurity=False)
        return hash.hexdigest(10)

    def get_artist_name(self):
        if self.artist:
            return self.artist.name
        return None

    def bind(self, rb_id):
        """
        Binds a track to a mixing software. All that binding does in a concrete sense is create/provide the data necessary for a track to be recognized by a mixing platform like rekordbox.
        """
        self.rb_id = rb_id

    def get_streaming_filename(self):
        """
        Generate a streaming filename for a rekordbox track.

        The streaming filename holds the streaming ID for a track by rekordbox convention.
        """
        return Track._get_streaming_filename_for_track(
            self.streaming_service, self.streaming_id
        )

    def to_rb_track(self, **kwargs):
        """
        Convert from convenience layer representation to a rekordbox compatible object mergeable into the RB Collection DB.
        """
        if not self.rb_id:
            raise DbBindingError(
                "Track must be bound to the RB db with bind(ID) before converting to a rekordbox representation."
            )

        # IDs required for joining to records within the RB database.
        rb_track = RbTrack(**kwargs)
        # TBD whether these fields are truly redundant, or if they affect different parts of RB DB linkages.
        rb_track.ID = self.rb_id
        rb_track.MasterSongID = self.rb_id
        # Magic codes pulled from inspecting the SQL state of a forced failed load of a tidal track into rekordbox.
        # The purpose of these fields as a collection is to force rekordbox to reload the tidal audio file and re-analyze the track.
        rb_track.ContentLink = 14
        rb_track.Analysed = 0
        rb_track.AnalysisUpdated = None
        rb_track.AnalysisDataPath = ""
        rb_track.ExtInfo = "null"
        rb_track.rb_data_status = 0
        rb_track.rb_local_data_status = 0

        streaming_filename = self.get_streaming_filename()
        if streaming_filename:
            # Rekordbox internally sets the filename and folderpath the same for streaming tracks. Since I don't know if this is the case for other streaming services, I'm defensively just triggering this behavior on tidal streamed tracks.
            # TODO: Confirm if this is the case for other streaming services
            if self.streaming_service == StreamingService.TIDAL:
                rb_track.FileNameL = streaming_filename
                rb_track.FolderPath = streaming_filename
        if self.isrc:
            rb_track.ISRC = self.isrc
        return rb_track

    def matches(self, track):
        for match_strategy in self.match_strategies:
            match_fn = getattr(self, match_strategy)
            match = match_fn(track)
            if match.found():
                return match
        return TrackMatch.no_match()

    def matches_fuzzy(self, track):
        track_name_similarity = ratio(self.title, track.title, score_cutoff=Track.FUZZY_SIMILARITY_SCORE_CUTOFF)
        artist_name_similarity = ratio(self.artist.name, track.artist.name, score_cutoff=Track.FUZZY_SIMILARITY_SCORE_CUTOFF)
        if track_name_similarity > self.FUZZY_SIMILARITY_SCORE_CUTOFF and artist_name_similarity > self.FUZZY_SIMILARITY_SCORE_CUTOFF:
            return TrackMatch.fuzzy_match_artist_and_title(self, track, (track_name_similarity + artist_name_similarity)/2.0)
        return TrackMatch.no_match()

    def _matches_name_and_artist(self, track_name, artist_name):
        if not self.artist:
            return False
        if self.title == track_name and self.artist.name == artist_name:
            return True

    def matches_name_and_artist(self, track):
        if not track.title or not track.artist or not track.artist.name:
            return TrackMatch.no_match()
        if self._matches_name_and_artist(track.title, track.artist.name):
            return TrackMatch.exact_match_artist_and_title(self, track)
        return TrackMatch.no_match()

    @staticmethod
    def from_rb_track(rb, rb_track):
        track = Track()
        track.collection_track_refs = {DjService.REKORDBOX: rb_track}
        track.rb_id = rb_track.ID
        track.title = rb_track.Title
        track.duration = rb_track.Length
        track.rb_artist_id = rb_track.ArtistID
        track.rb_album_id = rb_track.AlbumID

        artist = rb.get_artist_by_id(rb_track.ArtistID)
        if artist:
            track.artist = Artist(artist.Name)

        full_streaming_id = rb_track.FileNameL

        track.streaming_service = StreamingService(Track.get_streaming_service_from_streaming_id(full_streaming_id))
        track.streaming_id = Track.strip_prefix_from_streaming_id(full_streaming_id)
        track.isrc = str(rb_track.ISRC)
        track.key = str(rb_track.Key)
        
        return track

    @staticmethod
    def strip_prefix_from_streaming_id(full_id):
        """Rekordbox streaming IDs are formatted like "{STREAMING_SERVICE_KEY}:tracks:{STREAMING_CATALOG_ID}". Strip the {STREAMING_SERVICE_KEY}:tracks: portion."""
        return full_id[full_id.rfind(":") + 1 :]

    @staticmethod
    def get_streaming_service_from_streaming_id(full_id):
        """Rekordbox streaming IDs are formatted like "{STREAMING_SERVICE_KEY}:tracks:{STREAMING_CATALOG_ID}". Strip the :tracks:{STREAMING_CATALOG_ID}"""
        return full_id[: full_id.find(":")]