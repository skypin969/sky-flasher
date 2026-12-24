import sys

# Same colors as MiTool: bold green, bold red and bold white.
RESET = "\033[0m"
BOLD_WHITE = "\033[1;37m"
BOLD_GREEN = "\033[1;38;2;0;200;83m"
BOLD_RED = "\033[1;38;2;213;0;0m"
DIM_YELLOW = "\033[38;2;184;163;54m"  # folder paths shown under each choice (#B8A336)


def _paint(text, style):
    # Colors are added only when the output is a terminal, so text sent to a file or pipe stays plain.
    if not sys.stdout.isatty():
        return text
    return f"{style}{text}{RESET}"


def green(text):
    return _paint(text, BOLD_GREEN)


def red(text):
    return _paint(text, BOLD_RED)


def dim_yellow(text):
    return _paint(text, DIM_YELLOW)
