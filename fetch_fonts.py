"""Self-host the viewer's fonts (all SIL Open Font License, from Google Fonts) in out/fonts with their own family names:
Tamil Display = Baloo Thambi 2 (Tamil range only), Tamil Text = Mukta Malar (Tamil range), Latin Text = Hind Madurai (Latin range, lining digits),
Pixel = Silkscreen. Each face is limited by unicode-range, so one element can mix Tamil and Latin and each script picks its own face."""
import os, re, urllib.request
UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36'
WANT = [('Baloo+Thambi+2:wght@400..800', {'tamil': 'Tamil Display'}),
        ('Mukta+Malar:wght@400;600;700', {'tamil': 'Tamil Text'}),
        ('Hind+Madurai:wght@400;600;700', {'latin': 'Latin Text'}),
        ('Silkscreen:wght@400', {'latin': 'Pixel'})]
get = lambda u: urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': UA})).read()
os.makedirs('out/fonts', exist_ok=True); css = ['/* self-hosted from Google Fonts, SIL Open Font License 1.1; built by fetch_fonts.py */']
for fam, subsets in WANT:
    text = get(f'https://fonts.googleapis.com/css2?family={fam}&display=swap').decode()
    for subset, block in re.findall(r'/\* ([\w-]+) \*/\s*(@font-face \{.*?\})', text, re.S):
        if subset not in subsets: continue
        url = re.search(r'url\((https://[^)]+\.woff2)\)', block).group(1); weight = re.search(r'font-weight: ([\d ]+);', block).group(1)
        name = f"{subsets[subset].lower().replace(' ', '-')}-{weight.replace(' ', '-')}.woff2"
        if not os.path.exists(f'out/fonts/{name}'): open(f'out/fonts/{name}', 'wb').write(get(url))
        css.append(re.sub(r"font-family: '[^']+';", f"font-family: '{subsets[subset]}';", block).replace(url, name))
open('out/fonts/fonts.css', 'w').write('\n'.join(css) + '\n'); print('\n'.join(css[1:]))
