package com.kenan.trader

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.view.View

/** A plain line chart of the bot's own last closed M15 prices (about 24 h). Draws nothing it was not given. */
class ChartView(ctx: Context) : View(ctx) {
    private var values: List<Double> = emptyList()
    private val line = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.STROKE; strokeWidth = 4f; strokeJoin = Paint.Join.ROUND }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG).apply { style = Paint.Style.FILL }
    private val grid = Paint().apply { color = 0xFF1F2A3D.toInt(); strokeWidth = 2f }
    private val label = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFF8A94A6.toInt(); textSize = 28f }

    private var up = 0xFF19C37D.toInt()
    private var down = 0xFFE05C5C.toInt()

    /** Colours follow the chosen theme. */
    fun setColors(grid: Int, label: Int, up: Int, down: Int) {
        this.grid.color = grid
        this.label.color = label
        this.up = up
        this.down = down
        invalidate()
    }

    /** Trade levels drawn over the price line: (price, label, colour). The vertical range grows to include them. */
    private var levels: List<Triple<Double, String, Int>> = emptyList()
    private val levelPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeWidth = 3f
        pathEffect = android.graphics.DashPathEffect(floatArrayOf(18f, 10f), 0f)
    }
    private val levelText = Paint(Paint.ANTI_ALIAS_FLAG).apply { textSize = 26f; typeface = android.graphics.Typeface.DEFAULT_BOLD }

    fun setLevels(l: List<Triple<Double, String, Int>>) {
        levels = l
        invalidate()
    }

    fun setData(v: List<Double>) {
        values = v
        invalidate()
    }

    override fun onDraw(c: Canvas) {
        super.onDraw(c)
        val w = width.toFloat()
        val h = height.toFloat()
        for (i in 1..3) c.drawLine(0f, h * i / 4, w, h * i / 4, grid)
        if (values.size < 2) {
            c.drawText("لا توجد بيانات بعد", 24f, h / 2, label)
            return
        }
        val lo = (values + levels.map { it.first }).min()
        val hi = (values + levels.map { it.first }).max()
        val span = if (hi - lo < 1e-9) 1.0 else hi - lo
        val color = if (values.last() >= values.first()) up else down
        line.color = color
        fill.color = Color.argb(40, Color.red(color), Color.green(color), Color.blue(color))
        val pad = 36f
        val path = Path()
        values.forEachIndexed { i, v ->
            val x = w * i / (values.size - 1)
            val y = pad + (h - 2 * pad) * (1 - ((v - lo) / span)).toFloat()
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
        }
        val area = Path(path).apply { lineTo(w, h); lineTo(0f, h); close() }
        c.drawPath(area, fill)
        c.drawPath(path, line)
        for ((price, name, col) in levels) {
            val y = pad + (h - 2 * pad) * (1 - ((price - lo) / span)).toFloat()
            levelPaint.color = col
            levelText.color = col
            c.drawLine(0f, y, w, y, levelPaint)
            c.drawText(name + " " + String.format(java.util.Locale.US, "%.2f", price), w - 260f, y - 6f, levelText)
        }
        c.drawText(String.format(java.util.Locale.US, "%.2f", hi), 8f, 28f, label)
        c.drawText(String.format(java.util.Locale.US, "%.2f", lo), 8f, h - 8f, label)
    }
}
