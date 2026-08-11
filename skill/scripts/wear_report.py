from argparse import ArgumentParser


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(prog="wear-report")
    parser.add_argument("command", choices=["validate", "analyze", "release"])
    return parser


if __name__ == "__main__":
    build_parser().parse_args()
