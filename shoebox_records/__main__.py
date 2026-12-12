from .server import create_server


def main() -> None:
    """Run the MCP server over stdio using the configured local data directory."""
    create_server().run("stdio")


if __name__ == "__main__":
    main()
