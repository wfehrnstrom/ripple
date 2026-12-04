import logging
import pyrekordbox as prbox

from sqlalchemy import inspect
from sqlalchemy.exc import MultipleResultsFound

from pyrekordbox.masterdb import models as rbmodels

from ripple.models.track import Track
from ripple.models.streaming_service import StreamingService

log = logging.getLogger(__name__)

class RekordboxGateway:
    """
    Convenience gateway for common operations on rekordbox's database.

    Unless stated otherwise, assume that when id is referred to,
    the rekordbox id of the associated object is meant.
    """

    def __init__(self, db_file_path=None):
        if db_file_path:
            self.db = prbox.MasterDatabase(path=db_file_path)
        else:
            self.db = prbox.MasterDatabase()
        self.streaming_prefixes = {"tidal": "tidal:"}

    def __del__(self):
        self.db.close()

    def get_streaming_tracks(self, streaming_service: StreamingService):
        """Scan through the rekordbox DB collection for any tracks streamed from TIDAL. Return a dictionary keyed on the TIDAL ID of the rekordbox track. A key's mapped value is the track's representation in rekordbox."""
        query = self.db.query(rbmodels.DjmdContent)
        # If the track is a tidal track, it's FileNameL field will be prefixed with tidal:tracks:{ID} where {ID} is
        # some opaque string that we extract and use to hit the tidal API
        tidal_prefix_query_condition = (
            RekordboxGateway.streaming_filename_col().startswith(
                self.streaming_prefixes[streaming_service.value]
            )
        )
        results = query.filter(tidal_prefix_query_condition).all()

        id_to_track = {}

        for result in results:
            track = Track.from_rb_track(self, result)
            streaming_id = track.streaming_id
            id_to_track[streaming_id] = track

        return id_to_track

    def streaming_filename_col():
        """Get SQL Alchemy column for Streaming Track Filename in rekordbox db. This is usually the track's title."""
        return rbmodels.DjmdContent.FileNameL

    def streaming_foldername_col():
        """Get SQL Alchemy column for foldername containing streaming tracks in rekordbox db"""
        return rbmodels.DjmdContent.FolderPath

    def isrc_col():
        """Get SQL Alchemy column for ISRC in rekordbox db"""
        return rbmodels.DjmdContent.ISRC

    def key_col():
        return rbmodels.DjmdContent.Key

    def get_track_by_name(self, name):
        """Search for a rekordbox track by name"""
        query = self.db.query(rbmodels.DjmdContent)
        try:
            res = query.filter(rbmodels.DjmdContent.Title == name).one()
            return Track.from_rb_track(self, res)
        except MultipleResultsFound:
            log.error(f"Found multiple results for a name search '{name}' which should return a unique result. Returning None.")
            return None

    def get_streaming_id_of_track(self, title):
        """Query the rekordbox subtable "Content" for a tidal track. Return just its ID if found."""
        track = self.get_track_by_name(title)
        return track.streaming_id

    def get_artist_by_id(self, id):
        """Query the rekordbox subtable "DjmdArtist" by a rekordbox artist ID."""
        return self.db.get_artist(ID=id)

    def edit_track(self, track: rbmodels.DjmdContent):
        """
        Write a rekordbox track object to the rekordbox collection DB.

        Example of writing track to rekordbox db: https://github.com/dylanljones/pyrekordbox/blob/master/pyrekordbox/masterdb/database.py#L1972.
        """
        if track is not None:
            insp = inspect(track)
            if not insp.persistent and not insp.pending:
                track = self.db.session.merge(track)
                self.db.session.commit()
            else:
                print(
                    "Track changes are already persisted in the database. Skipping write operation."
                )

    def create_track(self, track: rbmodels.DjmdContent):
        """Create a new track entry"""
        pass