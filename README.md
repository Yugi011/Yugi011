<!--
  🎏 The pond below is 100% code.
  koi/generate_pond.py draws it and .github/workflows/pond.yml regenerates it every day.
-->

<div align="center">

<img src="assets/koi-pond.svg" width="100%" alt="Animated top-down koi pond: koi swimming between lily pads and lotus flowers, generated entirely with code" />

# Hi, I'm Adrian 🎏

**University computing student · FIRST Robotics · Unity game dev**

I like building things and understanding how they work on the inside,<br/>
from a competition robot to the koi swimming up there.

</div>

<br/>

### 🌊 What I'm working on

- 🎮 **A side-scroller in Unity**: a crow with a muscular humanoid body that can transform parts of itself. My own pixel art and enemy AI written from scratch.
- 🌿 **A Git & GitHub workshop**: so getting started with version control stops being scary.
- 🤖 **FIRST Robotics**: I competed in FIRST Tech Challenge and the FIRST Global Challenge.

### 🛠️ Tools

`C#` · `Unity` · `Java` · `C++` · `Git` · `GitHub`

### 🎏 The pond

<!-- KOI:START -->
Swimming today, November 30, 2026: **Kohaku** (white and red), **Yamabuki Ogon** (metallic gold) and **Tancho** (a single red spot on the head). <sub>Seed `20261130`.</sub>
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
