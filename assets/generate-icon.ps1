Add-Type -AssemblyName System.Drawing

$assetRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$bitmap = New-Object System.Drawing.Bitmap(256, 256, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
$graphics = [System.Drawing.Graphics]::FromImage($bitmap)
$graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
$graphics.Clear([System.Drawing.Color]::Transparent)

$tile = New-Object System.Drawing.Drawing2D.GraphicsPath
$tile.AddArc(18, 18, 220, 220, 180, 90)
$tile.AddArc(18, 18, 220, 220, 270, 90)
$tile.AddArc(18, 18, 220, 220, 0, 90)
$tile.AddArc(18, 18, 220, 220, 90, 90)
$tile.CloseFigure()
$gradient = New-Object System.Drawing.Drawing2D.LinearGradientBrush(
    (New-Object System.Drawing.Rectangle(18, 18, 220, 220)),
    ([System.Drawing.Color]::FromArgb(255, 139, 104, 237)),
    ([System.Drawing.Color]::FromArgb(255, 79, 119, 238)),
    35
)
$graphics.FillPath($gradient, $tile)

$orbitPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(90, 255, 255, 255), 7)
$graphics.DrawEllipse($orbitPen, 43, 43, 170, 170)

$cursor = New-Object System.Drawing.Drawing2D.GraphicsPath
$points = [System.Drawing.Point[]]@(
    (New-Object System.Drawing.Point(82, 57)),
    (New-Object System.Drawing.Point(173, 161)),
    (New-Object System.Drawing.Point(135, 158)),
    (New-Object System.Drawing.Point(116, 205)),
    (New-Object System.Drawing.Point(99, 198)),
    (New-Object System.Drawing.Point(116, 151)),
    (New-Object System.Drawing.Point(82, 57))
)
$cursor.AddPolygon($points)
$graphics.FillPath([System.Drawing.Brushes]::White, $cursor)
$outline = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(255, 43, 32, 75), 6)
$outline.LineJoin = [System.Drawing.Drawing2D.LineJoin]::Round
$graphics.DrawPath($outline, $cursor)

$dotBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(255, 255, 213, 105))
$graphics.FillEllipse($dotBrush, 174, 55, 25, 25)

$pngPath = Join-Path $assetRoot 'macro-studio.png'
$icoPath = Join-Path $assetRoot 'macro-studio.ico'
$bitmap.Save($pngPath, [System.Drawing.Imaging.ImageFormat]::Png)
$png = [System.IO.File]::ReadAllBytes($pngPath)
$stream = [System.IO.File]::Create($icoPath)
$writer = New-Object System.IO.BinaryWriter($stream)
$writer.Write([UInt16]0)
$writer.Write([UInt16]1)
$writer.Write([UInt16]1)
$writer.Write([Byte]0)
$writer.Write([Byte]0)
$writer.Write([Byte]0)
$writer.Write([Byte]0)
$writer.Write([UInt16]1)
$writer.Write([UInt16]32)
$writer.Write([UInt32]$png.Length)
$writer.Write([UInt32]22)
$writer.Write($png)
$writer.Dispose()
$stream.Dispose()
$graphics.Dispose()
$bitmap.Dispose()
$tile.Dispose()
$cursor.Dispose()
$gradient.Dispose()
$orbitPen.Dispose()
$outline.Dispose()
$dotBrush.Dispose()

Write-Output "Created $pngPath and $icoPath"
