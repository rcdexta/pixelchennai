"""Redraw one rendered tile as detailed isometric pixel art with a Gemini image model.

usage: uv run python ai_tile.py IN.png OUT.png [model] [size]
"""
import base64, os, sys, time, requests

PROMPT = """You are redrawing one tile of a large isometric pixel-art map of Chennai, India.
The input image is a clean procedural render: treat it as the exact layout. Every building footprint, building height,
road, railway, tree, water body, the beach and the sea must stay in exactly the same position, size and shape, because
neighbouring tiles must line up. Do not add, remove, move or resize buildings or roads.
Strict rules: open grass fields stay open grass with no buildings on them; sand stays sand; only draw sea where the input
already shows sea; empty ground stays empty apart from small street furniture; every building in the input keeps its exact
outline and number of floors; nothing new taller than a person may appear outside existing building footprints, except
trees, poles, stalls, vehicles and people. Add detail ON the existing shapes, never new shapes.

Redraw it as rich, hand-made isometric pixel art in the spirit of SimCity 2000 and RollerCoaster Tycoon, at a much
higher level of detail: window frames and iron window grills, sunshades over windows, balconies with railings,
ground-floor shopfronts on busy streets with colourful signboards, awnings and rolling shutters, faded paint and dark
monsoon stains on walls, black Sintex water tanks and laundry lines on terraces, compound walls and gates, power poles and
wires, auto-rickshaws, two-wheelers, buses, pedestrians, street vendors, tea stalls, crowds and stalls on the Marina beach,
waves with foam. Warm South Indian afternoon light from the left, consistent 2:1 isometric angle, crisp pixels, no blur,
no text overlays, no border, no perspective change. Output only the redrawn tile."""

def main():
    src, dst = sys.argv[1], sys.argv[2]
    model = sys.argv[3] if len(sys.argv) > 3 else 'gemini-3-pro-image'
    size = sys.argv[4] if len(sys.argv) > 4 else '2K'
    body = {'contents': [{'parts': [{'text': PROMPT},
                                    {'inline_data': {'mime_type': 'image/png', 'data': base64.b64encode(open(src, 'rb').read()).decode()}}]}],
            'generationConfig': {'responseModalities': ['IMAGE'], 'imageConfig': {'aspectRatio': '1:1', 'imageSize': size}}}
    t0 = time.time()
    r = requests.post(f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent',
                      headers={'x-goog-api-key': os.environ['GEMINI_API_KEY'], 'Content-Type': 'application/json'}, json=body, timeout=300)
    d = r.json()
    if r.status_code != 200:
        sys.exit(f"HTTP {r.status_code}: {d.get('error', {}).get('message', '')[:300]}")
    for part in d['candidates'][0]['content']['parts']:
        if 'inlineData' in part:
            open(dst, 'wb').write(base64.b64decode(part['inlineData']['data']))
            print(f'{dst} written in {time.time() - t0:.1f}s, usage {d.get("usageMetadata")}')
            return
    sys.exit(f'no image returned: {str(d)[:300]}')

if __name__ == '__main__':
    main()
