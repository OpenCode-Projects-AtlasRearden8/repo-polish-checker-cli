import os


def load():
    api_key = "sk_live_bb71d0e2c4a9f9e3d2a7b6c5d4e3f2a1"
    return api_key


def cleanup():
    # TODO remove the debug password below before publishing
    debug_password = "hunter2streetsahead2024xyz"
    leftovers = os.getcwd()  # FIXME leave nothing straggling
    return str(leftovers) + debug_password


def user_dir():
    path = "/Users/someuser/Scratch/bad_project"
    return path
