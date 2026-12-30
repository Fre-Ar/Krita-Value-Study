# Value Study for Krita

Perform value grouping studies of artworks programatically into up to 10 different values.

![Original, greyscale and three-group previews of Caravaggio’s The Calling of Saint Matthew](docs/comparison.png)

[Example image](docs/calling.png) · [Credits](docs/CREDITS.md)

## Install

1. Download the **Value-Study** plugin ZIP from **Releases**. Leave it zipped.
2. In Krita, choose **Tools → Scripts → Import Python Plugin from File** and select the ZIP.
3. Restart Krita. If needed, enable **Value Study** in **Krita → Preferences → Python Plugin Manager** and restart again.

## Use

Open an image and choose **Settings → Dockers → Value Study** to create a value study of the composite active canvas. By default it starts with **3 groups**. Check any combination of **Original**, **Greyscale** and **Grouped** to compare them side by side. Click **Refresh** after painting to re-run the grouping. 
It is not recommended to apply the grouping to images bigger than 2k (it takes 2 minutes with an 8k image), so consider a downscaled preview with a **Long edge** of 1000px or less.

| Action | macOS | Windows / Linux |
|---|---|---|
| Toggle canvas preview | ⌘⌥V | Ctrl+Alt+V |
| Toggle panel | ⌘⌥⇧V | Ctrl+Alt+Shift+V |

- **Faster preview** — Uncheck **Original** beside **Long edge** and try **320 px**. 
- **Distribution** — Switch between **Table**, **Histogram** and **Pie** to see how much of the image each group covers.
- **Add study layer** — Creates an opaque layer in 8-bit RGB/Alpha documents. Hide it before refreshing.

<details>
<summary>See more examples and display options</summary>

![Two through five groups](docs/groups.png)

<p align="center">
  <img src="docs/panel.png" width="300" alt="Value Study panel">
</p>

<table align="center">
  <tr>
    <th>Grouped histogram</th>
    <th>Full histogram</th>
  </tr>
  <tr>
    <td><img src="docs/histogram.png" width="400"></td>
    <td><img src="docs/histogram_full.png" width="400"></td>
  </tr>
  <tr>
    <th>Table</th>
    <th>Pie chart</th>
  </tr>
  <tr>
    <td><img src="docs/table.png" width="400"></td>
    <td><img src="docs/pie.png" width="400"></td>
  </tr>
</table>

</details>

## How it works

The plugin converts visible pixels to greyscale, optionally smooths them, then counts pixels at each brightness level. It chooses boundaries that minimize the squared differences between pixels and their group averages.

**Group means** displays those averages. **Fixed contrast** uses preset greys while keeping the same groups.
