# Discord Community Server & Discord MCP Research

## 1. Summary Recommendation

Setting up a Discord server with an official Discord Bot connected through a Model Context Protocol (MCP) server is a practical way to bootstrap channels, categories, roles, permission overwrites, and welcome posts cleanly. Once the server is built, you can also reuse the same Discord application (or a simple webhook) to announce verified tighter bounds in a `#records-feed` channel.

Two rules matter before connecting anything:

1. **Use an official Bot token, never a personal user token.** Automating a personal Discord account ("self-botting") violates Discord's Terms of Service and risks account bans.
2. **Scope down permissions after setup.** Grant `Manage Channels`, `Manage Roles`, `View Channels`, `Send Messages`, and `Embed Links` (or temporary `Administrator`) during initial setup, then remove `Administrator` / structural permissions once the layout is complete. Never commit the bot token to the repository.

---

## 2. Evaluation of Discord MCP Servers

### Comparison Matrix

| Server | Runtime | Auth Model | Structural Tools (Categories, Channels, Roles, Permissions) | Recommendation |
|---|---|---|---|---|
| [`SaseQ/discord-mcp`](https://github.com/SaseQ/discord-mcp) | Java (JDA) / Docker | Official Bot Token (`DISCORD_TOKEN`) | Yes: create/edit/delete text, voice, forum, stage channels; categories; roles; channel permission overwrites | **Recommended** from your three links |
| [`v-3/discordmcp`](https://mcpservers.org/servers/v-3/discordmcp) | Node.js (v16+) | Official Bot Token (`DISCORD_TOKEN`) | Minimalist: focused on `send_message`, `read_messages`, and basic discovery | Too limited for full server setup |
| [`zongwei-tang/discord-mcp`](https://glama.ai/mcp/servers/zongwei-tang/discord-mcp) | Node.js (v20+) | Personal account QR/token login (or token) | 400+ tools including admin, calls, DMs, raw HTTP escape hatch | **Avoid**: user-account automation violates Discord ToS and has an unnecessarily wide blast radius |
| [`OrygnsCode/discord-mcp`](https://github.com/OrygnsCode/discord-mcp) | Node.js (`npx @orygn/discord-mcp`) | Official Bot Token | Yes: 160+ tools, server blueprints, change previews, and undo | Strong alternative to `SaseQ/discord-mcp` if you prefer Node over Java/Docker |

### Detailed Notes

1. **`SaseQ/discord-mcp` (Best of your three links)**
   - Uses the Java Discord API (JDA) with an official Bot token (`DISCORD_TOKEN`) and optional `DISCORD_GUILD_ID`.
   - Supports creating/editing/deleting categories, text/voice/forum/stage channels, roles, and per-channel permission overwrites, plus posting/editing/pinning welcome messages.
   - Runs via Docker (`saseq/discord-mcp:latest`) or standalone JAR in either `stdio` or HTTP (`8085`) MCP mode.

2. **`v-3/discordmcp`**
   - Built for simple message reading and sending (`send-message`, `read-messages`) with a Bot token. It does not provide the full category, role hierarchy, and permission-overwrite tooling needed to build out a fresh server.

3. **`zongwei-tang/discord-mcp`**
   - Mimics the Discord web client and encourages personal-account login via QR code or user token (`~/.discord-mcp/account.json`). Because user-account automation ("self-botting") violates Discord's Terms of Service, it is not safe for a project's community server.

4. **`OrygnsCode/discord-mcp` (Alternative)**
   - Official Bot-token MCP server built specifically for server architecture, including declarative layout blueprints, previews of destructive changes, and undo support via `npx @orygn/discord-mcp init`.

---

## 3. Discord API & Permission Constraints

From the official Discord Developer Documentation (`MANAGE_CHANNELS` and `MANAGE_ROLES`):

- **`MANAGE_CHANNELS` (`0x10`)** is required to create, edit, delete, and reorder channels and categories.
- **`MANAGE_ROLES` (`0x10000000`)** is required to create/edit/assign roles **and** to modify channel permission overwrites (`PUT/DELETE /channels/{id}/permissions/{overwrite_id}`).
- **Role Hierarchy:** A bot cannot create, edit, assign, or delete any role at or above its own highest role in Server Settings -> Roles, and it cannot grant permissions that it does not hold itself.
- **2FA Requirement:** If your server enables "Require 2FA for Moderator Actions", ensure the bot account belongs to a 2FA-enabled developer account.

---

## 4. Proposed Shape Packing Discord Server Layout

A lean, focused layout avoids empty dead channels at launch:

- **Information (Read-only for `@everyone`, writable by Staff/Bot)**
  - `#welcome-and-rules`: Project overview, links to `https://targed.github.io/shape-packing/` and GitHub, and basic rules.
  - `#announcements`: Release notes (`shape-packing-worker`), coordinator updates, and major record milestones.
  - `#records-feed`: Automated webhook/bot feed when a verified tighter bound is accepted.
- **Contribute & Support**
  - `#getting-started`: Quick setup for the browser WASM cruncher and `shape-packing-worker` (`--cores`, `--thread-mode`, `--tier`, `--family`).
  - `#troubleshooting`: Bug reports, coordinator status, and platform issues.
- **Research & Geometry**
  - `#general`: General discussion and community chat.
  - `#packing-strategies` (Forum channel): Threads per shape family (`8_in_9`, `L_in_5`, Frontier Quads, etc.) and solver/L-BFGS ideas.
  - `#showcase`: Screenshots, SVG/JSON exports, and external packing imports (`/submit`).
- **Roles**
  - `@Admin`, `@Moderator`, `@Setup Bot`, `@Contributor` (optional self-assignable or awarded), `@Tester`.

---

## 5. Step-by-Step Setup Checklist

### What You Need to Do (One-Time in Browser)
1. **Create the Discord Server:** In Discord, click `+` -> *Create My Own* -> *For a club or community*, name it (e.g., `Shape Packing Grid`), and copy the **Server (Guild) ID** (enable *Developer Mode* in Discord Settings -> *Advanced*, then right-click the server icon -> *Copy Server ID*).
2. **Create the Bot Application:**
   - Open the [Discord Developer Portal](https://discord.com/developers/applications) and click **New Application**.
   - Go to **Bot** -> **Reset Token** and copy the token (save it in a password manager or local env var, never in git).
   - Under **Privileged Gateway Intents**, enable **Server Members Intent** and **Message Content Intent** if you plan to read messages or manage member roles.
3. **Invite the Bot to Your Server:**
   - Go to **OAuth2 -> URL Generator**.
   - Select scope: `bot`.
   - Select permissions: `Manage Channels`, `Manage Roles`, `View Channels`, `Send Messages`, `Embed Links`, `Read Message History`, `Manage Messages` (or `Administrator` temporarily during setup).
   - Open the generated URL and authorize the bot onto your new server.
   - In Discord -> **Server Settings -> Roles**, drag the bot's role **above** any roles you want it to create or assign.
4. **Configure the MCP Server Locally:**
   - Add `SaseQ/discord-mcp` (via Docker or JAR) or `OrygnsCode/discord-mcp` to your MCP client config with `DISCORD_TOKEN` and `DISCORD_GUILD_ID` in environment variables.

### What the Agent Can Do Once Connected
1. Create the categories, channels (`text`, `forum`), roles, and read-only permission overwrites.
2. Post and pin the initial `#welcome-and-rules` and `#getting-started` guides (including links to the live dashboard, `/contribute`, `/submit`, and `shape-packing-worker` releases).
3. Verify channel permissions and report back so you can revoke structural permissions (`Manage Channels` / `Manage Roles`) from the setup bot afterward.

---

## 6. Sources

- `SaseQ/discord-mcp`: https://github.com/SaseQ/discord-mcp
- `v-3/discordmcp`: https://mcpservers.org/servers/v-3/discordmcp
- `zongwei-tang/discord-mcp`: https://glama.ai/mcp/servers/zongwei-tang/discord-mcp
- `OrygnsCode/discord-mcp`: https://github.com/OrygnsCode/discord-mcp
- Discord Developer Portal & Permissions Docs (`MANAGE_CHANNELS`, `MANAGE_ROLES`, role hierarchy): https://discord.com/developers/docs/topics/permissions
