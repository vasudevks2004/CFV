"""Create original, clearly labeled placeholder SVG sprite art (no external artwork)."""
from pathlib import Path

colors = ["#a3e8c6", "#92b9f0", "#f0cf91", "#b6e7a0", "#f0a89e", "#b2b9bc"]
svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="100" viewBox="0 0 1200 100">']
for state, color in enumerate(colors):
    for frame in range(2):
        x = (state * 2 + frame) * 100
        y = 2 if frame else 0
        svg.append(f'<g transform="translate({x},{y})"><ellipse cx="50" cy="89" rx="28" ry="5" fill="#283d30"/>'
                   f'<path d="M26 38Q18 13 38 25L50 31 65 22Q85 15 76 39Q91 70 70 81H31Q13 70 26 38Z" fill="{color}"/>'
                   '<path d="M35 83v5m29-5v5" stroke="#567d65" stroke-width="6" stroke-linecap="round"/>')
        if state == 4:
            eyes = '<path d="m34 50 9 9m0-9-9 9m23-9 9 9m0-9-9 9" stroke="#273f31" stroke-width="3"/>'
        elif state == 3 or (state == 0 and frame):
            eyes = '<path d="M33 55q5-8 10 0m14 0q5-8 10 0" fill="none" stroke="#273f31" stroke-width="3"/>'
        else:
            eyes = '<ellipse cx="38" cy="54" rx="3" ry="5" fill="#273f31"/><ellipse cx="62" cy="54" rx="3" ry="5" fill="#273f31"/>'
        svg.append(eyes + '<path d="M44 65q6 6 12 0" fill="none" stroke="#273f31" stroke-width="2"/></g>')
svg.append('</svg>')
target = Path(__file__).resolve().parents[1] / 'local_foundry/assets/pet-placeholder.svg'
target.write_text(''.join(svg), encoding='utf-8')
print(f'Created original placeholder sprite sheet: {target}')
