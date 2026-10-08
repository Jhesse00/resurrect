# Setup and prerequisite collection

## Find the addresses and obtain media

- **Mac:** System Settings → Network → Wi-Fi (or Ethernet) → Details → TCP/IP → IPv4 address. Keep the Mac and Windows host on a mutually reachable LAN. Reserve both addresses in the router if possible.
- **Windows host:** use `Get-NetIPAddress -AddressFamily IPv4` and choose the physical LAN interface, not a VirtualBox, VMware, Tailscale, or link-local interface. During implementation the physical Ethernet address was `192.168.4.40/22`; recheck before configuration.
- **Windows ISO:** download the English Windows 11 **x64** disk image from [Microsoft](https://www.microsoft.com/en-us/software-download/windows11). Save it outside this repository. File Explorer → right-click → Copy as path provides the path. Do not choose ARM64 even if the Mac uses Apple Silicon: Windows runs on this x64 host.
- **ADK and WinPE:** install the Deployment Tools feature and the corresponding separate WinPE add-on from [Microsoft's ADK instructions](https://learn.microsoft.com/en-us/windows-hardware/get-started/adk-install). Use matching optional components and qualify compatibility with the selected Windows build.
- **Python runtime for WinPE:** obtain the Python 3.12 Windows x64 embeddable distribution from [Python.org](https://www.python.org/downloads/windows/). Extract it outside the repository. Its directory must contain `python.exe`, `python312.zip`, and `python312._pth`. Runtime compatibility must be tested in actual WinPE.
- **Model service:** create an API key in the [OpenAI API dashboard](https://platform.openai.com/api-keys), or use another configured compatible service. For OpenAI the base URL is `https://api.openai.com/v1`. Choose a model available to your account that supports JSON-schema Chat Completions; validate its response before relying on it. See the [official quickstart](https://developers.openai.com/api/docs/quickstart) and [structured-output guide](https://developers.openai.com/api/docs/guides/structured-outputs).

Do not put API keys in chat, Git, the dashboard, the endpoint, or the WinPE ISO. The model key belongs only in the controller environment.

On this host the official ADK/WinPE installers and Python embedded runtime are already staged under ignored `var/prerequisites/`. The verified Windows 11 ISO and genuine repair WIM are under `var/media/`, and the dedicated VM has been created with unattended installation initiated. Publisher verification and current lab evidence are described in [lab-preparation.md](lab-preparation.md). Installation completion and actual WinPE qualification are still required. Do not recreate or overwrite the existing dedicated VM.

## Install and configure

Install Python 3.12 and Node, then follow the dependency commands in README. For Windows service deployment use a regular CPython installation and verify the service runtime; local tests currently ran on Microsoft Store Python 3.12.10.

Generate local configuration on the Windows host from the repository root:

```powershell
.\.venv\Scripts\python.exe -m scripts.configure_lab --mac-host MAC_IP --windows-host WINDOWS_IP --network LAB_CIDR --model-name MODEL_NAME
```

The command prompts for an administrator password and creates `var/lab/` with unique per-role credentials, configuration, and private PKI. It never prints secrets. Protect this directory with an ACL allowing the service-owning account and SYSTEM; remove broad inherited access. On macOS use owner-only permissions for secret files.

For a provider using JSON-object mode, pass `--model-response-format json_object` and use the same `--response-format json_object` option with `scripts.model_probe`. DeepSeek was verified locally with base URL `https://api.deepseek.com` and model `deepseek-flash`. The model's JSON still undergoes strict Pydantic validation; provider mode cannot relax tool or approval policy. An automated operator setup may use `--admin-password-file` pointing to a protected local password file instead of interactive prompts. Never supply a password directly on the command line.

The bridge grants verifier and WinPE contain only the approval public key. The controller retains the signing secret.

Copy to the Mac only the source/build artifacts, `controller.json`, CA certificate, controller server certificate/key, and controller client certificate/key. Preserve their documented relative paths under `var/lab/`. Keep the CA private key offline on the host; do not distribute it to guests.

On the Mac:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
pip install --no-deps -e .
export RESURRECT_CONTROLLER_CONFIG="$PWD/var/lab/controller.json"
read -s RESURRECT_MODEL_API_KEY
export RESURRECT_MODEL_API_KEY
python -m scripts.serve controller --cert var/lab/pki/controller.pem --key var/lab/pki/controller.key
```

The silent `read` accepts the locally pasted API key. Trust the lab CA in the Mac/browser certificate store before opening `https://MAC_IP:8443`. Browser warnings must not be bypassed for acceptance.

On Windows, initially run the bridge in the foreground to verify configuration:

```powershell
$env:RESURRECT_BRIDGE_CONFIG=(Resolve-Path var/lab/bridge.json).Path
.\.venv\Scripts\python.exe -m scripts.serve bridge --port 9443 --cert var/lab/pki/bridge.pem --key var/lab/pki/bridge.key
```

Install it elevated using `scripts/install_bridge.ps1`. In Services set its Log On account to the account owning the dedicated VirtualBox registration before starting. Save real service-account discovery evidence as part of qualification.

Allow incoming TCP 9443 on the Windows host only from the Mac LAN address and the NAT host path needed by WinPE. Allow incoming TCP 8443 on the Mac from the lab network. Verify CA trust, DNS/IP SAN matching, and clocks; signatures allow at most 60 seconds of skew. No TLS verification-disable option exists in production clients.

## Dedicated VM and endpoint

```powershell
.\scripts\create_demo_vm.ps1 -WindowsIso 'FULL_ISO_PATH'
```

This creates only `Resurrect-Demo-W11`, with a receipt under `var/demo-vm.json`. Existing VMs are never reused or overwritten. Finish the normal Windows installation in VirtualBox, disable BitLocker completely, use English output, and run `scripts/capture_profile.ps1` inside the VM to collect stable disk/partition identities.

Install the endpoint inside the guest using `endpoint/installer.ps1` with the generated `endpoint.json` and CA certificate. Enroll its unqualified profile during bootstrap to observe actual signed telemetry; mutations remain disabled.

Disable Fast Startup/hibernation in the dedicated guest (`powercfg /hibernate off`) before taking the baseline, so every cold boot has a fresh endpoint boot identity. Shut Windows down normally and take a powered-off baseline snapshot. Record the real snapshot UUID. Refresh the baseline after endpoint/configuration changes.

## Build recovery media

Extract an appropriate edition's `install.wim` from official Windows media. If the ISO contains `install.esd`, export the intended index with DISM to a WIM. Record the index, Windows version, edition, language, and SHA256. Validate actual offline servicing against the selected OS; matching marketing version alone is insufficient.

Set `repair_wim_index` in `recovery.json`, then run `scripts/build_winpe.ps1` elevated from an ADK deployment-tools environment with the extracted Python runtime, recovery config, CA certificate, repair WIM, a new work directory, and an output ISO path. The script copies the repair WIM onto optical media rather than into WinPE RAM, installs pinned Python dependencies, and configures automatic agent startup.

The resulting ISO contains the recovery credential and must be protected as a credential-bearing artifact. It is not committed or distributed publicly.

If host DISM cannot initialize the stock image, retain installation and commit logs from servicing a copied base inside actual WinPE. Supply that WIM to the builder with `-ServicedBaseWim` and its mandatory observed `-ServicedBaseSha256`. The builder checks the hash and required component/language package artifacts, then packages fresh application files. This does not bypass qualification: verify installed components, authenticated agent startup, disk inspection, and trusted-source servicing on the finished ISO. Protect the work directory and ISO because both contain credentials.

Continue with [qualification](qualification.md). Building an ISO does not prove it boots or repairs Windows.

## Enable mTLS after initial qualification

The `serve` command accepts `--client-ca`; when supplied, TLS requires a trusted client certificate. Signed requests and approvals remain mandatory.

- Controller → bridge uses the generated controller-client certificate automatically.
- Copy recovery-client certificate/key into WinPE and set its `client_cert`/`client_key` config paths before rebuilding. Add optional copying through the build script parameters.
- Import an endpoint client certificate and private key into the guest's LocalMachine certificate store; set `client_certificate_thumbprint` in endpoint configuration.
- The controller listener also serves the dashboard, so its browser needs an imported client certificate before enabling required client certificates there. Export a dedicated client identity to a password-protected PFX for browser import; never distribute the controller signing secret.

Requalify transport after rebuilding media and update the approved ISO hash. Certificate expiration and rotation require an explicit local configuration update and acceptance check.
