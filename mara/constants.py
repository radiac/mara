DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9000

#: How long to wait for servers to stop when shutting down, in seconds
SHUTDOWN_TIMEOUT = 5.0

#: Version of the data format used to freeze and thaw the app, so that a restart can
#: refuse data from a version which it cannot read
FREEZE_FORMAT = 1

#: Environment variable which tells a process the file descriptor of its angel
ANGEL_ENV_VAR = "MARA_ANGEL_FD"

#: How long the angel waits for each stage of a restart, in seconds
HANDOVER_TIMEOUT = 30.0

#: Delay before the angel restarts a crashed process, which doubles for each
#: consecutive crash up to the maximum. A process which runs for longer than the stable
#: time resets it.
CRASH_DELAY_MIN = 0.5
CRASH_DELAY_MAX = 30.0
CRASH_STABLE_TIME = 60.0

#: Exit code when the ``mara`` command cannot find what to run, which the angel does
#: not retry
EXIT_TARGET_ERROR = 2
