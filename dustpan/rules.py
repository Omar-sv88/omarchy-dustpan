"""Cleanup targets that are just paths. Data only.

Several of these lists are ported from omasweep (MIT, (c) e2goon) and
Omarchy Cleaner (MIT, (c) momoledev). See NOTICE.

Row: id, section, tier, label, paths, busy
  tier  regen   rebuilt by the app, preselected while the app is closed
        opt     rebuilt, but expensive: never preselected
  paths globs; ~ $CACHE $DATA $CONFIG are expanded
  busy  words: a process name, re:REGEX over command lines, lock:GLOB
"""

ELECTRON = ["Cache", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache",
            "GrShaderCache", "ShaderCache", "CachedData", "CachedExtensionVSIXs", "CachedProfilesData",
            "Crashpad/completed"]

PATHS = [
    # Desktop and system
    ("thumbnails", "system", "regen", "Thumbnail cache", ["$CACHE/thumbnails/*", "~/.thumbnails/*"], ""),
    ("qt-caches", "apps", "regen", "Qt app caches",
     ["$CACHE/*/qmlcache", "$CACHE/*/*/qmlcache", "$CACHE/*/qtshadercache-*", "$CACHE/*/*/qtshadercache-*",
      "$CACHE/*/qtpipelinecache-*", "$CACHE/*/*/qtpipelinecache-*"], ""),
    ("webkitgtk", "apps", "regen", "WebKitGTK cache",
     ["$CACHE/webkitgtk/WebKitCache", "$CACHE/webkitgtk/MediaCache"], "WebKitNetworkProcess WebKitWebProcess"),
    ("telegram", "apps", "regen", "Telegram media cache",
     ["$DATA/TelegramDesktop/tdata/user_data*/cache", "$DATA/TelegramDesktop/tdata/user_data*/media_cache"],
     "telegram-desktop Telegram"),
    ("thunderbird", "apps", "regen", "Thunderbird network cache", ["$CACHE/thunderbird/*/cache2"],
     "thunderbird thunderbird-bin betterbird"),
    ("spotify", "apps", "opt", "Spotify cache (includes offline songs)", ["$CACHE/spotify"], "spotify"),
    ("kdenlive", "apps", "opt", "Kdenlive render cache", ["$CACHE/kdenlive"], "kdenlive"),
    ("gpu-shaders", "apps", "opt", "GPU shader caches",
     ["$CACHE/mesa_shader_cache", "$CACHE/mesa_shader_cache_db", "$CACHE/radv_builtin_shaders",
      "$CACHE/nvidia/GLCache", "~/.nv/GLCache", "~/.nv/ComputeCache", "$CACHE/lutris/shaders"], ""),
    ("zed", "apps", "regen", "Zed caches and logs",
     ["$CACHE/zed", "$DATA/zed/logs", "$DATA/zed/node/cache", "$DATA/zed/node/node-v*/cache"],
     "zed zeditor zed-editor"),
    # Games
    ("steam-cache", "games", "regen", "Steam web cache and logs",
     ["$DATA/Steam/appcache/httpcache", "$DATA/Steam/config/htmlcache", "$DATA/Steam/logs"], "steam steamwebhelper"),
    ("steam-shaders", "games", "opt", "Steam shader cache", ["$DATA/Steam/steamapps/shadercache"],
     "steam steamwebhelper fossilize_replay"),
    ("wine-caches", "games", "opt", "Wine and launcher caches",
     ["$CACHE/winetricks", "~/.winetrickscache", "$CACHE/lutris/installer", "$CONFIG/heroic/images-cache",
      "$CACHE/wine/*.msi"], "wine wine64 wineserver lutris heroic"),
    # AI
    ("huggingface", "ai", "opt", "Hugging Face models", ["$CACHE/huggingface/hub", "$CACHE/huggingface/xet"],
     "re:huggingface"),
    ("ml-models", "ai", "opt", "PyTorch and Whisper models", ["$CACHE/torch", "$CACHE/whisper"], ""),
    ("lmstudio", "ai", "opt", "LM Studio models", ["~/.lmstudio/models", "$CACHE/lm-studio/models"],
     "lm-studio re:LM.Studio"),
    ("opencode", "ai", "regen", "OpenCode cache", ["$CACHE/opencode"], "opencode"),
    ("asset-caches", "ai", "opt", "Other downloaded assets",
     ["$CACHE/argos-translate", "$CACHE/chrome-devtools-mcp", "$CACHE/lm-studio-updater"], ""),
    # Developer tools
    ("aur", "dev", "regen", "AUR build cache", ["$CACHE/yay/*", "$CACHE/paru/*", "$CACHE/pikaur/*"],
     "yay paru pikaur makepkg"),
    ("npm", "dev", "regen", "npm cache", ["~/.npm/_cacache", "~/.npm/_logs", "~/.npm/_prebuilds"], "npm npx"),
    ("pnpm", "dev", "regen", "pnpm metadata cache", ["$CACHE/pnpm"], "pnpm"),
    ("yarn", "dev", "regen", "Yarn cache", ["$CACHE/yarn", "~/.yarn/berry/cache"], "yarn"),
    ("bun", "dev", "regen", "Bun cache", ["~/.bun/install/cache", "$CACHE/bun", "$CACHE/.bun"], "bun bunx"),
    ("deno", "dev", "regen", "Deno cache",
     [f"$CACHE/deno/{d}" for d in ("deps", "remote", "gen", "npm", "registries")], "deno"),
    ("corepack", "dev", "regen", "Corepack cache", ["$CACHE/node/corepack"], "corepack pnpm yarn"),
    ("pip", "dev", "regen", "pip cache", ["$CACHE/pip"], "pip pip3"),
    ("poetry", "dev", "regen", "Poetry cache", ["$CACHE/pypoetry/cache", "$CACHE/pypoetry/artifacts"], "poetry"),
    ("cargo", "dev", "regen", "Cargo crate archives", ["~/.cargo/registry/cache"], "cargo rustc rust-analyzer"),
    ("cargo-sources", "dev", "opt", "Cargo sources and git checkouts",
     ["~/.cargo/registry/src", "~/.cargo/git/checkouts"], "cargo rustc rust-analyzer"),
    ("rustup", "dev", "regen", "rustup downloads", ["~/.rustup/downloads", "~/.rustup/tmp"], "rustup cargo rustc"),
    ("gradle", "dev", "regen", "Gradle build cache",
     ["~/.gradle/caches/build-cache-*", "~/.gradle/daemon", "~/.gradle/notifications", "~/.gradle/workers"],
     "re:GradleDaemon"),
    ("gradle-deps", "dev", "opt", "Gradle dependency cache", ["~/.gradle/caches/modules-2"], "re:GradleDaemon"),
    ("composer", "dev", "regen", "Composer cache", ["$CACHE/composer", "~/.composer/cache"], "composer php"),
    ("ruby", "dev", "regen", "RubyGems and Bundler cache",
     ["~/.gem/ruby/*/cache", "~/.gem/specs", "~/.bundle/cache", "$DATA/mise/installs/ruby/*/lib/ruby/gems/*/cache"],
     "gem ruby bundle"),
    ("dotnet", "dev", "regen", "NuGet HTTP cache",
     ["$DATA/NuGet/http-cache", "$DATA/NuGet/v3-cache", "$DATA/NuGet/plugins-cache"], "dotnet"),
    ("beam", "dev", "regen", "Hex and rebar3 cache", ["~/.hex/packages", "~/.hex/cache", "$CACHE/rebar3"],
     "mix elixir erl beam.smp"),
    ("zig", "dev", "regen", "Zig global cache", ["$CACHE/zig"], "zig"),
    ("ccache", "dev", "regen", "Compiler caches", ["$CACHE/ccache", "$CACHE/sccache"], "ccache sccache"),
    ("opam", "dev", "regen", "opam download cache", ["~/.opam/download-cache"], "opam"),
    ("android", "dev", "regen", "Android build cache", ["~/.android/cache", "~/.android/build-cache"], "re:gradle"),
    ("tool-caches", "dev", "regen", "Build and lint tool caches",
     ["$CACHE/node-gyp", "~/.node-gyp", "$CACHE/vite", "$CACHE/webpack", "$CACHE/eslint", "$CACHE/prettier",
      "~/.turbo/cache", "~/.parcel-cache", "$CACHE/ruff", "$CACHE/mypy", "$CACHE/pre-commit", "$CACHE/prisma",
      "~/.pyenv/cache", "~/.rbenv/cache", "$CACHE/terraform", "~/.dartServer/.analysis-driver",
      "~/.docker/buildx/cache", "$CACHE/typescript", "$CACHE/gopls", "$CACHE/goimports",
      "$CACHE/bazel/_bazel_*/cache/repos"],
     "node tsserver dmypy mypy ruff pre-commit terraform dart gopls bazel buildkitd"),
    ("electron-downloads", "dev", "regen", "Electron downloads and updaters",
     ["$CACHE/electron", "$CACHE/electron-builder", "$CACHE/antigravity-updater", "$CACHE/t3code-updater"], ""),
    ("gh", "dev", "regen", "GitHub CLI cache", ["$CACHE/gh"], "gh"),
    ("cloud-cli", "dev", "regen", "Cloud CLI caches and logs",
     ["~/.kube/cache/discovery", "~/.kube/cache/http", "$CONFIG/gcloud/logs", "~/.azure/logs"],
     "kubectl k9s az re:gcloud"),
    ("test-browsers", "dev", "opt", "Test browsers (Playwright, Puppeteer, Cypress)",
     ["$CACHE/ms-playwright/chromium*", "$CACHE/ms-playwright/firefox*", "$CACHE/ms-playwright/webkit*",
      "$CACHE/ms-playwright/ffmpeg*", "$CACHE/puppeteer", "$CACHE/Cypress"],
     "re:playwright re:puppeteer Cypress"),
    ("jetbrains", "dev", "regen", "JetBrains IDE logs", ["$CACHE/JetBrains/*/log", "$CACHE/Google/AndroidStudio*/log"],
     "idea pycharm webstorm goland clion rustrover rider phpstorm rubymine datagrip studio re:com\\.intellij"),
    ("oh-my-zsh", "dev", "regen", "Oh My Zsh cache", ["~/.oh-my-zsh/cache/[!c]*"], ""),
]

CHROMIUM_CACHES = ["GrShaderCache", "ShaderCache", "GraphiteDawnCache", "GPUPersistentCache",
                   "component_crx_cache", "Crash Reports/completed", "Crashpad/completed",
                   "*/Code Cache", "*/GPUCache", "*/DawnCache", "*/DawnGraphiteCache", "*/DawnWebGPUCache"]
CHROMIUM_MODELS = ["OptGuideOnDeviceModel", "OptGuideOnDeviceClassifierModel", "optimization_guide_model_store"]

# id, label, cache directory, profile directory, omarchy default-browser entry
CHROMIUM = [
    ("chromium", "Chromium", "chromium", "chromium", "chromium.desktop"),
    ("chrome", "Chrome", "google-chrome", "google-chrome", "google-chrome.desktop"),
    ("edge", "Edge", "microsoft-edge", "microsoft-edge", "microsoft-edge.desktop"),
    ("brave", "Brave", "BraveSoftware/Brave-Browser", "BraveSoftware/Brave-Browser", "brave-browser.desktop"),
    ("brave-origin", "Brave Origin", "BraveSoftware/Brave-Origin", "BraveSoftware/Brave-Origin",
     "brave-origin.desktop"),
    ("vivaldi", "Vivaldi", "vivaldi", "vivaldi", ""),
    ("opera", "Opera", "opera", "opera", ""),
]
# id, label, cache directory, profiles directory, process names
FIREFOX = [
    ("firefox", "Firefox", "mozilla/firefox", ".mozilla/firefox", "firefox"),
    ("zen", "Zen", "zen", ".zen", "zen zen-bin"),
    ("librewolf", "LibreWolf", "librewolf", ".librewolf", "librewolf"),
    ("ladybird", "Ladybird", "Ladybird", None, "Ladybird WebContent"),
]

PROTECTED_CACHE_NAMES = {"omarchy", "quickshell", "dustpan"}
PROTECTED_CACHE_SUFFIXES = (".bak", ".backup", ".orig", ".old")
