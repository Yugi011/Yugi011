<!--
  🎏 The pond below is 100% code.
  koi/generate_pond.py draws it and .github/workflows/pond.yml regenerates it every day.
-->

<div align="center">

<img src="assets/koi-pond.svg" width="100%" alt="Animated top-down koi pond: koi swimming between lily pads and lotus flowers, generated entirely with code" />

# Hi, I'm Adrian 🎏

**University computing student · Unity game dev · Aspiring AI & ML Engineer **

I like building things and understanding how they work on the inside,<br/>
from a competition robot, games, AI, to the koi swimming up there.

</div>

<br/>

### 🌊 What I'm working on

- 🎮 **A side-scroller in Unity**: a crow with a muscular humanoid body that can transform parts of itself. My own pixel art and enemy AI written from scratch.
- 🌿 **Learning AI & ML Engineering**

### 🛠️ Tools

`C#` · `Unity` · `Java` · `C++` · `Git` · `GitHub` · `python` · `pytorch` · `Jupyter Notebook`

### 🎏 The pond

<!-- KOI:START -->
Swimming today, December 18, 2026: **Tancho** (a single red spot on the head), **Yamabuki Ogon** (metallic gold) and **Shusui** (blue with red flanks). <sub>Seed `20261218`.</sub>
<!-- KOI:END -->

<details>
<summary><b>How does a koi made of code swim?</b></summary>
<br/>

No GIFs, no images, no JavaScript: the pond is an SVG written by a Python script (standard library only), and everything moves with native SVG SMIL animations.

1. **A spine.** Each koi is a line running from the nose (`s = 0`) to the tail (`s = 1`) that undulates with a traveling wave. The amplitude `A(s)` grows toward the tail, so the head barely moves while the tail sweeps:

   ```math
   y(s,t) = A(s)\,\sin\!\left(2\pi\left(\frac{s}{\lambda} - \frac{t}{T}\right)\right)
   ```

2. **Everything in fish coordinates.** The outline, fins, eyes, barbels and color patches are points `(s, v)` projected onto the bent spine, so the whole body flexes together.
3. **16 frames per tail beat.** Each part is exported as 16 versions of the same `path`, and the browser interpolates between them with `<animate attributeName="d">`.
4. **Paths without corners.** Each route is defined by its curvature, `κ(u) ∝ (1 − cos 4πu)^q + β`, and integrated into a curve. The script throws away any route that turns tighter than the koi itself, then `<animateMotion rotate="auto">` carries the fish along it.
5. **Synced ripples.** By measuring each route by arc length, the script knows where the koi's head will be at every second, and spawns ripples right there when it rises to the surface.
6. **A new pond every day.** A GitHub Action uses the date as the random seed: the varieties (Kohaku, Sanke, Showa, Tancho, Yamabuki Ogon, Shusui), their patterns, their routes, the lily pads and the lotus flowers all change.

```bash
python3 koi/generate_pond.py --seed 7 --no-readme   # try a different pond
```

</details>

<br/>

<div align="center">
<sub>The pond regenerates every day at midnight (UTC−4) · <a href="koi/generate_pond.py">read the code</a></sub>
</div>
