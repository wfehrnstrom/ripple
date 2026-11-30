import pyrekordbox as prbox

from sqlalchemy import inspect

from pyrekordbox.masterdb import models as rbmodels


class RekordboxGateway:
    """
    Convenience gateway for common operations on rekordbox's database.

    Unless stated otherwise, assume that when id is referred to,
    the rekordbox id of the associated object is meant.
    """

    def __init__(self):
        self.db = prbox.MasterDatabase()
        self.streaming_prefixes = {"tidal": "tidal:"}

    def __del__(self):
        self.db.close()

    # TODO: generalize this to any streaming service
    def get_tidal_tracks(self):
        """Scan through the rekordbox DB collection for any tracks streamed from TIDAL. Return a dictionary keyed on the TIDAL ID of the rekordbox track. A key's mapped value is the track's representation in rekordbox."""
        query = self.db.query(rbmodels.DjmdContent)
        # If the track is a tidal track, it's FileNameL field will be prefixed with tidal:tracks:{ID} where {ID} is
        # some opaque string that we extract and use to hit the tidal API
        tidal_prefix_query_condition = (
            RekordboxGateway.streaming_filename_col().startswith(
                self.streaming_prefixes["tidal"]
            )
        )
        results = query.filter(tidal_prefix_query_condition).all()

        id_to_track = {}

        for result in results:
            tidal_id = RekordboxGateway.strip_prefix_from_streaming_id(
                getattr(result, RekordboxGateway.streaming_filename_col().key)
            )
            id_to_track[tidal_id] = result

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

    def strip_prefix_from_streaming_id(full_id):
        """Rekordbox streaming IDs are formatted like "{STREAMING_SERVICE_KEY}:tracks:{STREAMING_CATALOG_ID}". Strip the {STREAMING_SERVICE_KEY}:tracks: portion."""
        return full_id[full_id.rfind(":") + 1 :]

    def get_track_by_name(self, name):
        """Search for a rekordbox track by name"""
        query = self.db.query(rbmodels.DjmdContent)
        return query.filter(rbmodels.DjmdContent.Title == name).one()

    def get_streaming_id_of_track(self, title):
        """Query the rekordbox subtable "Content" for a tidal track. Return just its ID if found."""
        track = self.get_track_by_name(title)
        return RekordboxGateway.strip_prefix_from_streaming_id(
            getattr(track, RekordboxGateway.streaming_filename_col().key)
        )

    def get_artist_by_id(self, id):
        """Query the rekordbox subtable "DjmdArtist" by a rekordbox artist ID."""
        return self.db.get_artist(ID=id)

    def write_track(self, track: rbmodels.DjmdContent):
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