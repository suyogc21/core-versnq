# Server hardening plan

Written 25 Nov 2026 from a read-only check of the production server (222.167.207.64). Status: **plan, for Suyog's approval; work starts 26 Nov.** Nothing has been changed yet.

The server is shared: Core, AMS, n8n and the Versnq website all run on it. Steps marked **(whole server)** affect AMS too. Per our rule, AMS is never touched without Suyog's yes, so each of those steps needs his OK on the day.

## What's already fine
- **Firewall (ufw):** only 22 (SSH), 80 and 443 are open.
- **Databases and Redis** are not reachable from outside. Every app listens on 127.0.0.1 behind nginx.
- **HTTPS with HSTS.** Inside Core: row-level security, 15-minute JWTs, hashed rotating refresh tokens in HttpOnly cookies, Argon2, 2FA, sign-in limits.

## The gaps, in the order we fix them

### Step 1 (whole server): SSH keys only. Urgent.
**Today:** `PermitRootLogin yes` and `PasswordAuthentication yes`. Anyone on the internet can keep guessing the root password.

**Done safely, so we can't lock ourselves out:**
1. **Check the way back in first:**
   - Confirm the hosting provider's web console (VNC/emergency console) opens and that Suyog can log in there. This is the backup door if SSH breaks.
   - List `/root/.ssh/authorized_keys` and confirm our deploy key is there and works (it does today).
2. **Ask who else logs in with a password** (an AMS developer? the provider?). Give each of them a key first, or agree they stop.
3. **Keep one SSH session open** the whole time. Never close it until a new login has been proven.
4. Change `/etc/ssh/sshd_config` (via a file in `sshd_config.d/`, keeping the original as a backup):
   - `PasswordAuthentication no`
   - `KbdInteractiveAuthentication no`
   - `PermitRootLogin prohibit-password` (root by key only)
   - `MaxAuthTries 3`
5. Run `sshd -t` (checks the config), then reload SSH (`systemctl reload ssh`). A reload doesn't drop the open session.
6. **From a second window:**
   - a key login must work;
   - a password login must be refused (`ssh -o PubkeyAuthentication=no …` → "Permission denied (publickey)").
7. Only then close the old session.

**Undo, if anything goes wrong:** delete the new file in `sshd_config.d/` and reload. Use the provider console if SSH is unreachable.

**Later, optional:**
- a non-root user with sudo, so root is never logged in to directly;
- moving SSH to a non-standard port. That cuts noise, not risk, so it's low priority.

**Done 28 Nov 2026:** keys only. Password login refused, root by key only, MaxAuthTries 3. The original config is at `/root/sshd_config.backup-2026-11-28`.

### Step 1b (whole server): one key per project, no shared root key (Suyog, 28 Nov)
Today every project session (Core, AMS, Algo, website, ACE) logs in as root with the same key. The plan:
1. **Suyog's personal key** becomes the only key for root. It's added and tested before anything is removed.
2. **One Linux user and key per project:** `core`, `ams`, `algo`, `website`, `ace`.
   - Each owns only its folder.
   - Each can run only its own deploy and backup script through a narrow sudo rule. **No free Docker access:** the docker group is root-equivalent.
3. **Core first:** set up the `core` user and a limited deploy script, then prove a full deploy works with it. Then each other project, **only with Suyog's yes for each**.
4. When every project works with its own key, the shared root key (`ams-deploy-claude@versnq`) is removed from root.

**Progress, 28 Nov 2026:**
- **Suyog's personal root key** (`suyog-personal`): added and tested. It's also in the provider panel.
- **The `core` user:**
  - key `core-session@versnq` (on Suyog's Mac at `~/.ssh/versnq_core`);
  - may only run `sudo /usr/local/sbin/core-deploy <commit>` (backup, unpack `/home/core/upload/core-deploy.tgz`, build) and `sudo /usr/local/sbin/core-status`;
  - no Docker, no other sudo, can't read `.env.prod`;
  - deploy bundles with `..`, absolute paths or `.env` files are refused;
  - a test deploy and a status check both worked.
- **Honest limit:** a Core deploy can still change Core's own `docker-compose` file. That guards against mistakes and leaked keys in *other* projects, not against a malicious Core deploy.
- **Next:** users for `ams`, `algo`, `website` and `ace` (each with Suyog's yes). The shared root key stays until they're done, because those sessions still use it.
- **Deploying Core from now on:** `scp` the bundle to `core@…:/home/core/upload/core-deploy.tgz`, then `ssh core@… sudo /usr/local/sbin/core-deploy <commit>`. Anything beyond deploying (database scripts, demo data) needs Suyog's root key.

### Step 2 (whole server): fail2ban
- Install fail2ban (an Ubuntu package).
- **SSH jail:** 5 failures in 10 minutes → banned for 1 hour.
- **nginx jail:** bans IPs that hammer sign-in pages or scan for files (PHP or WordPress probes).
- Whitelist our own IP so we can't ban ourselves.
- **Check:** `fail2ban-client status sshd` shows the jail is active.

### Step 3 (Core sites only): request limits in nginx
- A per-IP limit for Core's addresses (e.g. 20 requests a second with a burst of 40), returning 429 above that.
- Uploads keep their own size limits.
- AMS's existing limit on its biometric endpoint (`iclock`) is not touched.
- **Check:** a quick burst from our machine gets 429s, and normal use is unaffected (the walkthrough test passes).

### Step 4 (whole server): TLS and version header
- `ssl_protocols TLSv1.2 TLSv1.3;` (drops the outdated 1.0 and 1.1).
- `server_tokens off;` (stops showing the nginx version).
- `nginx -t` before reloading.
- **Check:** an SSL Labs scan of a Core address, aiming for grade A.
- **Risk:** very old devices (e.g. Android 4) can no longer connect. **For AMS, check first:** do any biometric machines connect over HTTPS with old TLS? If they do, keep 1.2+ for Core only and leave AMS as it is.

### Step 5 (Core, before ZOC's data): off-server backups
- Today the nightly backups (14 days kept) sit on the same server, so a dead server means lost backups.
- **Choose one** (Suyog decides):
  - **(a) the Raspberry Pi plan** (parked until the Pi is set up);
  - **(b) cheap object storage** (Backblaze B2 or similar: a few hundred rupees a month at our size; needs Suyog's account).
- Backups are encrypted before they leave the server.
- **Do one test restore**, into a scratch database, to prove the backups actually work.

### Step 6 (needs Suyog's Cloudflare account): DDoS protection and hiding the server
- Put the domain on **Cloudflare's free plan**: the DNS moves to Cloudflare, with the orange-cloud proxy on the web addresses.
- **Effect:**
  - floods are absorbed by Cloudflare;
  - the server's real IP is hidden;
  - basic bot protection.
- **Afterwards:**
  - set nginx to read the visitor's real IP from Cloudflare's header (otherwise our sign-in limits see only Cloudflare's IPs);
  - optionally allow 80 and 443 only from Cloudflare's IP ranges.
- **Check:** every company subdomain and the payment webhooks still work, since gateways must still reach us.

## Order and time

| Step | Time | Needs |
|---|---|---|
| 1 SSH | ~30 min | Suyog present, provider console checked |
| 2 fail2ban | ~20 min | OK for whole server |
| 3 nginx limits | ~20 min | none |
| 4 TLS / header | ~15 min | AMS biometric check |
| 5 Off-site backups | ~1 hour | Choice of Pi or storage account |
| 6 Cloudflare | ~1 hour | Suyog's Cloudflare account and DNS access |

Before each step there's a backup of the file being changed. After each step comes the check listed with it, then Core's health check and a sign-in on acme.core.versnq.in.
