# Security policy

## What Desktop Save States can touch

- The service and the `savestate` command run as **your user**, with no network access.
- They only freeze and unfreeze cgroups inside **your own** `app.slice`
  (`/sys/fs/cgroup/user.slice/user-UID.slice/user@UID.service/app.slice/`), and read
  `/proc` to map windows to apps.
- The only code that runs as root is the pacman install hook: it enables or disables the
  user service and, on removal, unfreezes any frozen app.

## Supported versions

Security fixes go into the latest release.

## Reporting a vulnerability

Please **don't** open a public issue. Report it privately through GitHub:
**Security → Report a vulnerability** on the repository page. You'll get a reply within a
few days.
