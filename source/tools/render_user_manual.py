"""Keep the original handbook command pointed at the shared offline renderer."""

if __package__:
    from .render_compatibility_manual import main
else:
    from render_compatibility_manual import main


if __name__ == '__main__':
    main()
