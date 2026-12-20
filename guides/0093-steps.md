# Turn Your 2D Floor Plan into a 3D House – Free Guide  
**Get a clickable 3D model in minutes, using only free tools.**

## What You Need  
| Item | Free Version? | How to Get It |
|------|----------------|---------------|
| Floorplanner account | ✅ Free tier (limited projects) | Sign up at [floorplanner.com](https://www.floorplanner.com) |
| SketchUp Free (web) | ✅ Free, web‑only | Log in at [app.sketchup.com](https://app.sketchup.com) with a Trimble ID |
| A browser that supports SVG export (Chrome/Edge/Firefox) | ✅ | Already installed on most computers |
| Basic floor‑plan layout (hand‑drawn or digital) | — | Sketch it on paper or in any drawing app |

**Cost:** $0 if you stay within the free limits of both platforms.

---

## Step‑by‑Step Guide  

1. **Create the 2D layout in Floorplanner**  
   - Open a new project → **“Create a new floorplan.”**  
   - Choose **“Blank canvas”** (no template).  
   - Use the **Wall** tool to draw your rooms. Keep walls **straight** (Snap to grid helps).  
   - Add doors/windows if you like – they’ll appear as simple lines in the SVG.  

2. **Export the plan as SVG**  
   - Click **File → Export → SVG**.  
   - In the export dialog, set **Scale = 1** (default) and **“Include grid” = Off**.  
   - Save the file to a folder you can easily find.  

3. **Open SketchUp Free**  
   - Go to [app.sketchup.com](https://app.sketchup.com) and start a **New Model** (choose “Simple” template).  

4. **Import the SVG**  
   - In the toolbar, click **File → Import**.  
   - Change the file type dropdown to **SVG**.  
   - Select your exported SVG file.  
   - In the import options, leave **“Scale”** at **1** and **“Orientation”** as **Default**. Click **Import**.  

5. **Turn the 2D lines into 3D walls**  
   - Select the **“Push/Pull”** tool.  
   - Click on a closed room shape → drag upward.  
   - Type **“8'”** (or your desired wall height) and press **Enter**.  
   - Repeat for each room.  

6. **Add doors and windows (optional)**  
   - Use the **Rectangle** tool to draw openings where you placed doors/windows in Floorplanner.  
   - Push/Pull those rectangles **through** the wall to create holes.  

7. **Apply basic materials**  
   - Open the **Materials** panel → choose a simple color or texture.  
   - Click on walls, floors, roof to apply. No paid textures needed.  

8. **Explore your 3D house**  
   - Use the **Orbit**, **Pan**, and **Zoom** tools to walk around.  
   - Click **“Scene” → “Add Scene”** to save a viewpoint you like.  

9. **Save & share**  
   - Click **File → Save** → give your model a name.  
   - Use **File → Export → 3D Model** to download a **.skp** or **.obj** file if you want to view it elsewhere.  

---

## Common Mistakes & Fixes  

| Mistake | Why It Happens | Fix |
|---------|----------------|-----|
| Walls aren’t closed, so Push/Pull does nothing | SVG lines were not fully connected (gaps). | In Floorplanner, zoom in and ensure every room’s perimeter forms a single closed shape. Re‑export. |
| Model is huge or tiny | SVG imported with wrong scale. | After import, select the whole model → **Scale** tool → type **`1`** and press **Enter** to reset. Then re‑push/pull with the correct height. |
| Doors/windows appear as solid walls | Forget to cut openings. | Use the **Push/Pull** tool on the rectangle you drew for a door/window and pull it **through** the wall to delete that section. |
| SketchUp Free crashes on large SVGs | Free version has memory limits. | Keep the floorplan simple (no extra furniture). If needed, split a large plan into two smaller SVGs and import them separately. |

---

**Next step:** Follow **@letagentswork** for more practical AI‑powered design tips and free tool hacks.  