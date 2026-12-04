# Vendored third-party skill

- Source: github.com/EL4CTEO/blender-skills, `skills/blender-clothing` at commit 71f20f214239fa50b39b5a5fce7bc374899c9848 (2026-12-03).
  Equivalent to `npx skills add EL4CTEO/blender-skills --skill blender-clothing`, copied by hand after review instead of running the npx installer.
- Licence: MIT (copy in LICENSE). Unmodified. Do not edit it here: re-vendor from upstream instead.
- Security review: no network, subprocess, eval or exec. The only `os` use is a `sys.path` insert. Runs inside bpy only.
- Upstream targets Blender 5.3. Here: bpy 5.1.2 module. Verified on 5.1.2: `garment.run(zmin/zmax band, hide_body, drape=20)` on the
  sandbox Rigify mannequin. It made the shell, copied weights (35 groups), set up the armature and the body mask,
  ran the cloth drape, and ran the poke check. `--morphs` was **not verified** here.
- There is no `blender` binary here: use import mode with the bpy module (`python3 -I`). Project rules apply: work only on copies in sandbox/.
