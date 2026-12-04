from pprint import pprint
from tqdm import tqdm

from ripple.models.track import Track
from ripple.models.streaming_service import StreamingService

MAX_TIDAL_API_RESULT_AMT = 20
PPRINT_CHAR_LIM = 120


def pprint_msg(msg, header_msg=None):
    div = ""
    footer_div = ""
    if header_msg:
        div = ["-" for _ in range(len(msg) + len(header_msg) + 2)]
        midpoint = len(div) // 2
        div[
            midpoint
            - (len(header_msg) // 2)
            - 1 : midpoint
            + (len(header_msg) // 2)
            + 1
        ] = f" {header_msg} "
        div = "".join(div)
        footer_div = "".join(["-" for _ in range(min(len(msg), PPRINT_CHAR_LIM))])
    else:
        footer_div = div = "".join(["-" for _ in range(min(len(msg), PPRINT_CHAR_LIM))])

    print(div)
    pprint(msg)
    print(footer_div)


def pprint_obj(o, header_msg=None):
    pprint_msg(vars(o), header_msg)


def paginate_list(l, pagination_amt=MAX_TIDAL_API_RESULT_AMT):
    return [
        l[i : min(i + pagination_amt, len(l))] for i in range(0, len(l), pagination_amt)
    ]


def add_all_optional_results_from(fn, *args):
    result = fn(*args)
    if result is None:
        result = []
        if verbose:
            print(
                f"Didn't get a response back for {fn.__name__}({', '.join(map(str, args))})"
            )
    return result


def check_tidal_catalogue_for_freshness(td, paginated_track_tidal_ids, verbose):
    """For a set of paginated tidal IDs, lookup those IDs in the remote TIDAL catalog. Return a dictionary keyed on every streaming ID that was found mapped to the track's full metadata."""
    id_to_result = {}

    msg = "Checking for stale tidal tracks in the local rekordbox database"
    for tidal_track_ids in tqdm(paginated_track_tidal_ids, msg):
        # TODO: Probably some way to get all needed track information to replace stale tracks in one go.
        #  Right now, a track is considered stale if it doesn't have a current entry in tidal's catalogue for the tidal # ID it currently has.
        result_tracks = td.lookup_ids(tidal_track_ids)
        if result_tracks is not None:
            id_to_result.update(
                {str(track.streaming_id): track for track in result_tracks}
            )
        elif verbose and result_tracks is None:
            print(
                f"Didn't get a response back for tidal track ids: {", ".join(tidal_track_ids)}"
            )

    return id_to_result

def replace_track(rb, stale_track, new_track, dry_run=False, verbose=False):
    new_track.bind(stale_track.rb_id)
    print(
        f"Writing replacement track {new_track.title} with streaming ID {new_track.streaming_id} and RB ID {new_track.rb_id} to rekordbox database..."
    )
    if not dry_run:
        rb.edit_track(new_track.to_rb_track())
    elif verbose:
        print("Dry run: skipped actual write.")

def prompt_replace_one_track(rb, stale_track, new_track, allow_abort, dry_run, verbose):
    """Prompt human input on whether to replace track or not. Return whether to continue with replacement operations"""
    if allow_abort:
        options_str = "(y/n/stop)"
    else:
        options_str = "(y/n)"

    conf = input(
        f"Confirm track replacement:\r\nOld Track {(stale_track.streaming_id, stale_track.title, stale_track.artist.name)} -> New Track {(new_track.streaming_id, new_track.title, new_track.artist.name)} to rekordbox database? {options_str}: "
    )

    if conf.lower() == "y":
        replace_track(rb, stale_track, new_track, dry_run, verbose)
        return True
    elif allow_abort and conf.lower() == "stop":
        print("User requested stop to replacement. Aborting.")
        return False
    else:
        print("Skipping writing a replacement track for {track_name}.")
        return True

def prompt_replace_one_track_of_many(rb, stale_track, new_track, dry_run, verbose):
    return prompt_replace_one_track(rb, stale_track, new_track, True, dry_run, verbose)


def analyze_tidal_tracks(rb, td, verbose, dry_run):
    """Scan the user's full Rekordbox DB for tidal tracks that are stale. For all stale tracks, refresh them by fetching newer information from the TIDAL catalogue."""
    streaming_service = StreamingService.TIDAL
    if verbose:
        print("Beginning Stale tidal track cleanup...")

    # Get all tidal track ids, paginated to the maximum amount of filter IDs the TIDAL API will accept
    streaming_id_to_track = rb.get_streaming_tracks(streaming_service)
    stale_streaming_ids = _get_stale_streaming_ids(rb, td, streaming_id_to_track, verbose)
    print(
        f"Found {len(stale_streaming_ids)} stale IDs out of {len(streaming_id_to_track)} total IDs"
    )

    found_replacement_count = 0
    msg = "Replacing all stale tidal tracks."
    proceed = True
    for stale_streaming_id in tqdm(stale_streaming_ids, msg):
        stale_track = streaming_id_to_track[stale_streaming_id]
        track_name = stale_track.title
        print(f"\t- {track_name}")

        artist_name = stale_track.get_artist_name()
        if artist_name is None:
            if verbose:
                print(
                    f"Skipping finding a replacement track for {track_name} because it isn't associated with any artist in Rekordbox. Please fixup track and try again."
                )
            continue

        # TODO: Implement some fuzzy match algorithm to ensure that the replacement track isn't actually just some random track. Right now it only matches a replacement track on an exact match, which is too strict.
        replacement_track_match = td.lookup_track(stale_track, verbose=verbose)
        if not replacement_track_match.found():
            if verbose:
                print(
                    f"Couldn't find a replacement track on TIDAL for {track_name} by {artist_name}"
                )
            continue

        found_replacement_count += 1

        # Change the tidal_id_to_track mapping to a tuple to signal we've found a replacement track
        replacement_track = replacement_track_match.matching[1]
        streaming_id_to_track[stale_streaming_id] = (stale_track, replacement_track)
        if verbose:
            print(
                f"Old Track {(stale_streaming_id, track_name, artist_name)} -> {(str(replacement_track.streaming_id), replacement_track.title, replacement_track.artist.name)}"
            )
            print(
                "--------------COMPARISON BETWEEN OLD AND NEW REKORDBOX TRACK---------------------"
            )
            pprint_obj(stale_track, "STALE TRACK")
            pprint_obj(replacement_track, "NEW TRACK")

        if replacement_track_match.is_fuzzy():
            proceed = prompt_replace_one_track_of_many(rb, stale_track, replacement_track, dry_run, verbose)
            if not proceed:
                break
        else:
            replace_track(rb, stale_track, replacement_track, dry_run, verbose)

    print(
        f"Found replacements for {found_replacement_count}/{len(stale_streaming_ids)} stale tidal tracks."
    )

def _get_stale_streaming_ids(rb, td, streaming_id_to_track, verbose):
    """ For all passed streaming services, find tracks in rekordbox collection that are stale. Return the set of streaming ids that are stale for each."""
    streaming_id_to_track = rb.get_streaming_tracks(StreamingService.TIDAL)
    paginated_track_tidal_ids = paginate_list(list(streaming_id_to_track.keys()))
    original_tidal_ids = set(streaming_id_to_track.keys())

    tidal_id_to_catalogue_result = check_tidal_catalogue_for_freshness(
        td, paginated_track_tidal_ids, verbose
    )

    # The stale IDs are the ones that were requested but we didn't get a response back for.
    return (original_tidal_ids - set(tidal_id_to_catalogue_result.keys()))


def refresh_single_track(track_name, artist_name, rb, td, verbose, dry_run):
    """Lookup a single track in Rekordbox and refresh its information from the tidal catalogue."""
    stale_track = rb.get_track_by_name(track_name)
    if not stale_track:
        print(
            f'This tool is only for refreshing a single track that already exists in your rekordbox database - Either couldn\'t find track named "{track_name}" by "{artist_name}", or multiple copies of it exist.'
        )
        return

    replacement_track_match = td._lookup_track(track_name, artist_name, verbose=verbose)

    if replacement_track_match.found():
        replacement_track = replacement_track_match.matching[1]
        if verbose:
            print(
                "--------------COMPARISON BETWEEN OLD AND NEW REKORDBOX TRACK---------------------"
            )
            pprint_obj(stale_track, "STALE TRACK")
            pprint_obj(replacement_track, "NEW TRACK")
        prompt_replace_one_track(rb, stale_track, replacement_track, False, dry_run, verbose)