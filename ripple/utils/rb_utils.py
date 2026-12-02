from pprint import pprint

from ripple.models.dj_service import DjService

verbose = True

def get_track_info(args):
    """Get raw data for a rekordbox track within the rekordbox collection."""
    rb = args.rb
    td = args.td
    track_names = args.track_names

    for track_name in track_names:
        if verbose:
            print(f"Searching for '{track_name}'...")
        track = rb.get_track_by_name(track_name)
        if not track:
            print(f"Couldn't find track '{track_name}'.")
            continue
        rb_track = track.collection_track_refs[DjService.REKORDBOX]
        pprint(vars(rb_track))
        if verbose:
            print("Has tidal result?:")
            result = td.lookup_track(track_name, track.artist.name)
            if result.found():
                pprint(vars(result.matching[1]))
            else:
                print("No Tidal result found.")