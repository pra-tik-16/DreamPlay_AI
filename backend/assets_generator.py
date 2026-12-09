import os, time, json, requests
from PIL import Image, ImageDraw
from io import BytesIO

BASE_DIR    = os.path.dirname(os.path.abspath(__file__))
ASSETS_ROOT = os.path.normpath(os.path.join(BASE_DIR, "..", "templates", "shooter", "assets"))


HF_MODEL  = "black-forest-labs/FLUX.1-schnell"
HF_URL    = f"https://router.huggingface.co/hf-inference/models/{HF_MODEL}"
HF_HEADERS = {
    "Content-Type":  "application/json",
}

# ── Asset specs ───────────────────────────────────────────────────────────────
# Sprite sheets: width = frame_w * frames, height = frame_h
# Single images: width = frame_w, height = frame_h

ASSET_SPECS = {
    # role → (frame_w, frame_h, num_frames, subfolder)
    "enemy":      (64,  64,  2, "enemies"),
    "player":     (64,  64,  2, "player"),
    "weapon":     (64,  64,  1, "player"),
    "bullet":     (16,  32,  1, "bullets"),
    "background": (800, 450, 1, "backgrounds"),
    "object":     (64,  64,  1, "objects"),
}

def get_sheet_filename(role, name):
    fw, fh, frames, subfolder = ASSET_SPECS[role]
    suffix = "_sheet" if frames > 1 else ""
    return f"{name}{suffix}.png", subfolder

# ── Prompts ───────────────────────────────────────────────────────────────────

ROLE_PROMPTS = {
    "enemy": (
        "pixel art sprite sheet, 2 animation frames side by side horizontal, "
        "{name} creature, frame1: wings up or action pose A, frame2: wings down or action pose B, "
        "bright vivid colors, white background, clean thick outline, 2D game sprite, "
        "exactly 2 equal frames, no text, no labels"
    ),
    "player": (
        "pixel art sprite sheet, 2 animation frames side by side horizontal, "
        "{name} character, frame1: idle standing pose, frame2: attacking or shooting pose, "
        "bright vivid colors, white background, clean thick outline, 2D game sprite, "
        "exactly 2 equal frames, no text, no labels"
    ),
    "weapon": (
        "pixel art {name} weapon, side view, bright vivid colors, "
        "white background, clean thick outline, simple 2D game sprite"
    ),
    "bullet": (
        "pixel art {name} projectile, glowing bright yellow, "
        "white background, simple small 2D game sprite"
    ),
    "background": (
        "2D pixel art {name} game background scene, {hint}, "
        "wide panoramic landscape, vivid saturated colors, "
        "highly detailed, cinematic, no characters, no text, no UI"
    ),
    "object": (
        "pixel art {name}, bright vivid colors, white background, "
        "clean thick outline, simple 2D game sprite"
    ),
}

ENV_HINTS = {
    "space":    "stars nebula dark sky planets galaxies",
    "forest":   "green trees sunlight grass nature",
    "desert":   "sand dunes hot sun dry cacti",
    "city":     "buildings roads urban skyline night",
    "ocean":    "underwater coral reef blue water fish",
    "jungle":   "dense tropical trees vines green humid",
    "snow":     "white snow ice mountains winter blizzard",
    "volcano":  "lava fire eruption dark rocks",
    "cave":     "dark rocky underground stalactites",
    "arctic":   "frozen tundra ice glaciers polar",
    "sky":      "clouds blue sky sunny aerial",
    "ruins":    "ancient crumbling stone abandoned",
    "swamp":    "murky water fog twisted trees",
    "beach":    "sand waves palm trees sunset tropical",
    "mountain": "rocky peaks snow clouds altitude",
}

def build_prompt(role, name):
    t    = ROLE_PROMPTS.get(role, "pixel art {name} 2D game sprite")
    hint = ENV_HINTS.get(name, name)
    return t.replace("{name}", name).replace("{hint}", hint)


# ── HuggingFace generation ────────────────────────────────────────────────────

def generate_via_huggingface(prompt, gen_w, gen_h, retries=3):
    print(f"   HF → {prompt[:70]}...")
    payload = {
        "inputs": prompt,
        "parameters": {
            "width":               gen_w,
            "height":              gen_h,
            "num_inference_steps": 4,
            "guidance_scale":      0.0,
        }
    }
    for attempt in range(retries):
        try:
            r = requests.post(HF_URL, headers=HF_HEADERS,
                              data=json.dumps(payload), timeout=90)
            if r.status_code == 200:
                if len(r.content) < 5000:
                    print(f"    Attempt {attempt+1}: too small ({len(r.content)}B), retrying...")
                    time.sleep(5)
                    continue
                img = Image.open(BytesIO(r.content)).convert("RGBA")
                print(f"   HF {img.size} ({len(r.content)//1024}KB)")
                return img
            elif r.status_code == 503:
                print(f"   Model loading, waiting 20s...")
                time.sleep(20)
            elif r.status_code == 429:
                print(f"   Rate limited, waiting 15s...")
                time.sleep(15)
            else:
                print(f"    Attempt {attempt+1}: {r.status_code} — {r.text[:80]}")
                time.sleep(3)
        except Exception as e:
            print(f"    Attempt {attempt+1}: {e}")
            time.sleep(3)
    print("   HF failed after all retries")
    return None


# ── Main entry ────────────────────────────────────────────────────────────────

def generate_asset(role, name):
    """
    Generates sprite sheet (2 frames) for animated roles (enemy, player)
    or single image for weapon/bullet/background.
    Saves to library. Returns browser-relative path or None on failure.
    """
    if role not in ASSET_SPECS:
        raise ValueError(f"Unknown role: '{role}'")

    fw, fh, frames, subfolder = ASSET_SPECS[role]
    filename, _  = get_sheet_filename(role, name)
    folder_abs   = os.path.join(ASSETS_ROOT, subfolder)
    os.makedirs(folder_abs, exist_ok=True)
    save_path    = os.path.join(folder_abs, filename)

    prompt = build_prompt(role, name)

    # Generate at 512x512 always (model fails on small sizes)
    # For sprite sheets: generate wide image (1024x512) then split/resize
    if frames == 2:
        # Generate wide sprite sheet: 1024x512 → resize to 128x64
        raw = generate_via_huggingface(prompt, 1024, 512)
        if raw is None:
            print(f"   No image for {role}:{name}")
            return None
        # Resize to final sheet size (frame_w*2 x frame_h)
        final = raw.resize((fw * 2, fh), Image.LANCZOS)
    else:
        # Single image: generate 512x512 → resize to target
        raw = generate_via_huggingface(prompt, 512, 512)
        if raw is None:
            print(f"   No image for {role}:{name}")
            return None
        final = raw.resize((fw, fh), Image.LANCZOS)

    final.save(save_path, "PNG")
    print(f"   Saved: {filename} ({frames} frame{'s' if frames>1 else ''})")

    return f"assets/{subfolder}/{filename}"