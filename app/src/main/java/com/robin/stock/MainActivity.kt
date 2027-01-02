package com.robin.stock

import android.app.DownloadManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.pm.PackageManager
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import android.content.Intent
import android.content.res.Configuration
import android.graphics.*
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Environment
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.view.Gravity
import android.view.View
import android.widget.*
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.Executors

class MainActivity : AppCompatActivity() {
    private val base = "https://robin-stock-api-production.up.railway.app"
    private val prefs by lazy { getSharedPreferences("robin", MODE_PRIVATE) }
    private val appVersionName by lazy { packageManager.getPackageInfo(packageName, 0).versionName ?: "0.0.0" }
    private val executor = Executors.newFixedThreadPool(3)
    private val homeRefreshHandler = Handler(Looper.getMainLooper())
    private val updateHandler = Handler(Looper.getMainLooper())
    private val entryAlertHandler = Handler(Looper.getMainLooper())
    private val signalRefreshHandler = Handler(Looper.getMainLooper())
    private var signalFollowUpTask: Runnable? = null
    private var entryAlertTask: Runnable? = null
    private var entryAlertChecking = false
    private var entryAlertDialog: AlertDialog? = null
    private var homeEntryMonitorStatus: TextView? = null
    private var homeEntryMonitorDetails: LinearLayout? = null
    private var updatePollTask: Runnable? = null
    private var updateStatusView: TextView? = null
    private val autoRefreshMs = 30_000L
    private val notifyTaskIds = setOf("market_review", "volume_price", "combined_pair", "limitup_single", "early_pair", "late_pair", "low_position", "dragon_tiger", "capital_behavior", "capital_watch_daily", "weekly_review")
    private val red = Color.rgb(218, 45, 61)
    private val green = Color.rgb(20, 143, 102)
    private var overviewBox: LinearLayout? = null
    private var sectorBox: LinearLayout? = null
    private var overviewData: JSONObject? = null
    private var sectorKind = "industry"
    private var homeSessionCode = ""
    private var homeSessionDate = ""
    private var homeIsLive = false
    private var refreshTick = 0
    private val isNight by lazy { (resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES }
    private val ink by lazy { if (isNight) Color.rgb(234, 237, 243) else Color.rgb(35, 38, 44) }
    private val muted by lazy { if (isNight) Color.rgb(170, 178, 191) else Color.rgb(122, 126, 134) }
    private val panelColor by lazy { if (isNight) Color.rgb(31, 36, 46) else Color.WHITE }
    private val pageColor by lazy { if (isNight) Color.rgb(18, 22, 30) else Color.rgb(245, 247, 250) }
    private val actionColor by lazy { if (isNight) Color.rgb(65, 36, 44) else Color.rgb(255, 241, 242) }
    private lateinit var root: LinearLayout
    private lateinit var scroller: ScrollView
    private lateinit var nav: LinearLayout
    private var researchTask = ""
    private var researchTaskTitle = ""
    private var researchCode = ""
    private var researchStockName = ""
    private var stockCatalog = JSONObject()
    private var catalogOffline = true
    private var taskRefreshAction: (() -> Unit)? = null
    private var watchlistRefreshAction: (() -> Unit)? = null
    private var watchlistLastRequestElapsedMs = 0L
    private var watchlistFollowUpTask: Runnable? = null
    private var currentTab = 0
    private var stockDetailOpen = false
    private var stockReturnTab = 1
    private var researchSection = "daily"
    private var validationSection = "performance"
    private val pageScrollMemory = PageScrollMemory()
    private var scrollRestoreListener: View.OnLayoutChangeListener? = null
    private var scrollRestoreTimeout: Runnable? = null
    private var pageGeneration = 0
    private var minuteGeneration = 0
    private var selectedCode = ""
    private var isForeground = false
    private var homeRefreshTask: Runnable? = null
    private var homeMarketStatus: TextView? = null
    private var homeCandidatesBox: LinearLayout? = null
    private var homeSignalStatus: TextView? = null
    private var homeSignalItems: LinearLayout? = null
    private var homeRefreshCounter = 0
    private val validCode = Regex("[0-9]{6}")
    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()
    private fun label(value: String, size: Float = 15f, bold: Boolean = false) = TextView(this).apply {
        text = value; textSize = size; setTextColor(if (bold) ink else muted)
        setPadding(0, dp(5), 0, dp(5))
        if (bold) setTypeface(typeface, Typeface.BOLD)
    }
    private fun surface(color: Int, radius: Int = 16) = GradientDrawable().apply {
        setColor(color); cornerRadius = dp(radius).toFloat()
    }
    private fun card(title: String) = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(12), dp(16), dp(14))
        background = surface(panelColor)
        root.addView(this, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(12) })
        if (title.isNotEmpty()) addView(label(title, 19f, true))
    }
    private fun action(title: String, click: () -> Unit) = Button(this).apply {
        text = title; textSize = 14f; isAllCaps = false; setTextColor(red)
        backgroundTintList = android.content.res.ColorStateList.valueOf(actionColor)
        setOnClickListener { click() }
    }
    private fun codeInput() = EditText(this).apply {
        hint = "输入六位股票代码"; textSize = 16f; isSingleLine = true
        inputType = android.text.InputType.TYPE_CLASS_NUMBER
        filters = arrayOf(android.text.InputFilter.LengthFilter(6))
    }
    private fun checked(input: EditText, run: (String) -> Unit) {
        val code = input.text.toString().trim()
        if (validCode.matches(code)) run(code) else input.error = "请输入六位股票代码"
    }
    private fun watchCodes(): List<String> {
        val saved = prefs.getString("watchlist", null)
        return WatchlistPolicy.codes((saved ?: prefs.getString("watch", "").orEmpty()).split(","))
    }
    private fun saveWatch(code: String) {
        prefs.edit().putString("watchlist", (watchCodes() + code).distinct().joinToString(",")).apply()
        Toast.makeText(this, "已加入自选", Toast.LENGTH_SHORT).show()
    }
    private fun researchStock(code: String): JSONObject? {
        val rows = stockCatalog.optJSONArray("items") ?: return null
        return (0 until rows.length()).mapNotNull { rows.optJSONObject(it) }.firstOrNull { it.optString("code") == code }
    }
    private fun stockHistory(stock: JSONObject): List<JSONObject> {
        val rows = stock.optJSONArray("history") ?: JSONArray()
        return (0 until rows.length()).mapNotNull { rows.optJSONObject(it) }.sortedBy { it.optString("date") }
    }
    private fun roleName(stock: JSONObject) = when (stock.optString("role")) {
        "core" -> "原研究核心观察"; "comparison" -> "补充比较"; else -> "产业链研究观察"
    }
    private fun applyCatalog(data: JSONObject): Boolean {
        val rows = data.optJSONArray("items") ?: return false
        if (data.optInt("schema_version") != 1 || (0 until rows.length()).any {
            val stock = rows.optJSONObject(it)
            stock == null || !validCode.matches(stock.optString("code")) || stock.optString("name").isBlank() ||
                (stock.optJSONArray("history")?.length() ?: 0) == 0
        }) return false
        stockCatalog = data
        val defaults = (0 until rows.length()).mapNotNull { rows.optJSONObject(it) }
            .filter { it.optBoolean("default_watch") }.map { it.optString("code") }
        val result = WatchlistPolicy.seed(watchCodes(), prefs.getString("research_seeded_codes", "").orEmpty().split(","), defaults)
        prefs.edit().putString("watchlist", result.watchlist.joinToString(","))
            .putString("research_seeded_codes", result.seededCodes.joinToString(",")).apply()
        return true
    }
    private fun loadBundledCatalog() {
        val cached = runCatching { JSONObject(prefs.getString("research_stock_catalog", "").orEmpty()) }.getOrNull()
        if (cached != null && applyCatalog(cached)) return
        runCatching { assets.open("research_stocks.json").bufferedReader().use { JSONObject(it.readText()) } }
            .getOrNull()?.let { applyCatalog(it) }
    }
    private fun refreshCatalog(done: (Boolean) -> Unit) {
        fetch("/api/research-stocks") { data, _ ->
            val fresh = data != null && data.optBoolean("ok") && applyCatalog(data)
            catalogOffline = !fresh || data?.optBoolean("_offline") == true
            if (fresh) prefs.edit().putString("research_stock_catalog", data.toString()).apply()
            done(fresh)
        }
    }
    private fun openStock(code: String) {
        if (!stockDetailOpen) stockReturnTab = currentTab
        selectedCode = code; stockDetailOpen = true; showTab(2)
    }
    private fun openResearchArchive() {
        stockDetailOpen = false; researchSection = "archive"; showTab(2)
    }
    private fun request(path: String): JSONObject {
        val conn = URL(base + path).openConnection() as HttpURLConnection
        conn.connectTimeout = 12000; conn.readTimeout = 25000
        try {
            if (conn.responseCode !in 200..299) error("HTTP ${conn.responseCode}")
            return JSONObject(conn.inputStream.bufferedReader().use { it.readText() })
        } finally { conn.disconnect() }
    }
    private fun fetch(path: String, accept: ((JSONObject) -> Boolean)? = null, result: (JSONObject?, String?) -> Unit) {
        val generation = pageGeneration
        executor.execute {
            val data = runCatching {
                request(path).also {
                    if (accept != null && !accept(it)) error("服务器未返回可用正文或成果清单")
                    if (it.optBoolean("ok") && (path.startsWith("/api/research") || path.startsWith("/api/daily-results") || path.startsWith("/api/recommendations?") || path.startsWith("/api/tasks") || path.startsWith("/api/task-runs") || path.endsWith("/research")))
                        prefs.edit().putString("cache:$path", it.toString()).apply()
                }
            }.recoverCatching {
                val cached = prefs.getString("cache:$path", null) ?: throw it
                JSONObject(cached).also { document ->
                    if (accept != null && !accept(document)) throw it
                    document.put("_offline", true)
                }
            }
            runOnUiThread {
                if (!isDestroyed && generation == pageGeneration) result(data.getOrNull(), data.exceptionOrNull()?.message)
            }
        }
    }
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        loadBundledCatalog()
        ResearchNotificationWorker.schedule(applicationContext)
        selectedCode = savedInstanceState?.getString("code") ?: prefs.getString("selected", prefs.getString("watch", "")).orEmpty()
        val shell = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setBackgroundColor(pageColor) }
        root = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(12), dp(16), dp(16)) }
        scroller = ScrollView(this).apply { isFillViewport = true; addView(root) }
        shell.addView(scroller, LinearLayout.LayoutParams(-1, 0, 1f))
        nav = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setBackgroundColor(panelColor); elevation = dp(5).toFloat() }
        shell.addView(nav, LinearLayout.LayoutParams(-1, -2))
        setContentView(shell)
        ViewCompat.setOnApplyWindowInsetsListener(shell) { view, insets ->
            val bars = insets.getInsets(WindowInsetsCompat.Type.systemBars() or WindowInsetsCompat.Type.ime())
            view.setPadding(bars.left, bars.top, bars.right, bars.bottom); insets
        }
        stockDetailOpen = savedInstanceState?.getBoolean("stock_detail", false) ?: false
        stockReturnTab = savedInstanceState?.getInt("stock_return", 1) ?: 1
        researchSection = savedInstanceState?.getString("research_section") ?: "daily"
        validationSection = savedInstanceState?.getString("validation_section") ?: "performance"
        val scrollKeys = savedInstanceState?.getStringArrayList("scroll_keys").orEmpty()
        val scrollValues = savedInstanceState?.getIntegerArrayList("scroll_values").orEmpty()
        pageScrollMemory.restore(scrollKeys.zip(scrollValues).toMap())
        if (intent.getBooleanExtra("open_research", false)) {
            stockDetailOpen = false; researchSection = "daily"; showTab(2)
        } else showTab(savedInstanceState?.getInt("tab") ?: 0)
    }
    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        if (intent.getBooleanExtra("open_research", false)) {
            stockDetailOpen = false; researchSection = "daily"; showTab(2)
        }
    }
    override fun onSaveInstanceState(outState: Bundle) {
        pageScrollMemory.rememberCurrent(scroller.scrollY)
        val savedScroll = pageScrollMemory.snapshot()
        outState.putInt("tab", currentTab); outState.putString("code", selectedCode)
        outState.putBoolean("stock_detail", stockDetailOpen); outState.putInt("stock_return", stockReturnTab)
        outState.putString("research_section", researchSection); outState.putString("validation_section", validationSection)
        outState.putStringArrayList("scroll_keys", ArrayList(savedScroll.keys))
        outState.putIntegerArrayList("scroll_values", ArrayList(savedScroll.values))
        super.onSaveInstanceState(outState)
    }
    override fun onResume() {
        super.onResume()
        isForeground = true
        requestResearchNotificationPermission()
        if (currentTab == 0) {
            overviewBox?.let { loadOverview(it) }
            val status = homeMarketStatus
            val candidates = homeCandidatesBox
            if (status != null && candidates != null) loadMarket(status, candidates)
            val signalStatus = homeSignalStatus
            val signalItems = homeSignalItems
            if (signalStatus != null && signalItems != null) loadSignals(signalStatus, signalItems)
        }
        if (currentTab == 1 && WatchlistQuotePolicy.shouldRefreshOnResume(
                watchlistLastRequestElapsedMs, SystemClock.elapsedRealtime()
            )) watchlistRefreshAction?.invoke()
        taskRefreshAction?.invoke()
        checkNewResearchReports()
        resumePendingUpdateIfReady()
        startHomeAutoRefresh()
        startEntryAlertPolling()
    }
    private fun requestResearchNotificationPermission() {
        if (Build.VERSION.SDK_INT < 33) return
        if (checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) return
        if (prefs.getBoolean("research_notification_permission_asked", false)) return
        prefs.edit().putBoolean("research_notification_permission_asked", true).apply()
        requestPermissions(arrayOf(android.Manifest.permission.POST_NOTIFICATIONS), 1002)
    }
    private fun startEntryAlertPolling() {
        stopEntryAlertPolling()
        val task = object : Runnable {
            override fun run() {
                if (!isForeground || isDestroyed) return
                checkEntryAlerts()
                entryAlertHandler.postDelayed(this, 60_000L)
            }
        }
        entryAlertTask = task
        entryAlertHandler.post(task)
    }

    private fun stopEntryAlertPolling() {
        entryAlertTask?.let { entryAlertHandler.removeCallbacks(it) }
        entryAlertTask = null
    }

    private fun checkEntryAlerts() {
        if (entryAlertChecking) return
        entryAlertChecking = true
        executor.execute {
            val result = runCatching { request("/api/entry-alerts") }
            val data = result.getOrNull()
            runOnUiThread {
                entryAlertChecking = false
                if (!isForeground || isFinishing || isDestroyed) return@runOnUiThread
                if (data == null) {
                    homeEntryMonitorStatus?.text = "建仓监控接口连接失败 · 未完成本次核验"
                    homeEntryMonitorDetails?.apply {
                        removeAllViews()
                        addView(label("服务器请求失败；不能将接口故障当成没有信号。请稍后点击刷新。", 12f))
                    }
                    return@runOnUiThread
                }
                homeEntryMonitorStatus?.let { status ->
                    status.text = if (!data.optBoolean("ok")) {
                        "建仓监控暂不可用 · " + data.optString("status", "行情核验失败")
                    } else if (!data.optBoolean("session_live")) {
                        "A股当前不在连续竞价时段 · 暂停实时建仓提醒"
                    } else {
                        "监控 " + data.optInt("monitored") + " 只有效推荐股 · 北京时间 " +
                            data.optString("time_cn")
                    }
                    homeEntryMonitorDetails?.let { panel ->
                        panel.removeAllViews()
                        val items = data.optJSONArray("assessments") ?: JSONArray()
                        for (i in 0 until items.length()) {
                            val item = items.optJSONObject(i) ?: continue
                            val strength = when (item.optString("level")) {
                                "technical_confirmed" -> "量价与板块部分确认 · 非完整买入信号"
                                "invalidated" -> "已触发失效条件 · 原计划取消"
                                else -> "进入观察价位 · 其他条件待核验"
                            }
                            panel.addView(label(item.optString("name") + " " +
                                item.optString("code") + " · " + strength, 14f, true))
                            val gates = item.optJSONArray("gates") ?: JSONArray()
                            val pending = (0 until gates.length()).mapNotNull { gates.optJSONObject(it) }
                                .filter { it.optString("status") != "passed" }.take(3)
                                .joinToString("；") { it.optString("detail") }
                            if (pending.isNotBlank())
                                panel.addView(label("待核验：" + pending, 12f))
                        }
                        if (items.length() == 0) {
                            val message = when {
                                !data.optBoolean("ok") ->
                                    "核验未完成：接口或行情不可用，不能判断是否触发建仓条件。"
                                !data.optBoolean("session_live") ->
                                    "非实时交易时段，等待下一个连续竞价时段重新核验。"
                                data.optInt("monitored") == 0 ->
                                    "今日暂无符合日期及来源要求的有效推荐记录。"
                                else ->
                                    "已完成本轮检查，暂未发现进入建仓观察价位的有效推荐股。"
                            }
                            panel.addView(label(message, 12f))
                        }
                    }
                }
                val old = prefs.getString("entry_alert_seen_keys", null)
                val alerts = EntryAlertPolicy.pending(data, old)
                if (alerts.isEmpty() || entryAlertDialog?.isShowing == true) return@runOnUiThread
                val first = alerts.first()
                val message = alerts.take(3).joinToString("\n\n") { item ->
                    (if (item.optString("level") == "technical_confirmed") "【量价与板块部分确认】" else "【触达观察价位】") +
                    item.optString("name") + " " + item.optString("code") +
                    " · ¥" + item.optString("price") +
                    "（计划价位 ¥" + item.optString("range_low") + "—" +
                    item.optString("range_high") + "）\n" +
                    "北京时间报价：" + item.optString("as_of") + "\n" +
                    item.optString("warning")
                } + if (alerts.size > 3) "\n另有 " + (alerts.size - 3) + " 只" else ""
                if (!prefs.edit().putString("entry_alert_seen_keys",
                        EntryAlertPolicy.record(old, alerts)).commit()) return@runOnUiThread
                entryAlertDialog = AlertDialog.Builder(this)
                    .setTitle(if (alerts.any { it.optString("level") == "technical_confirmed" })
                        "推荐股条件核验进展" else "推荐股触达建仓观察价位")
                    .setMessage(message + "\n\n注意：不是全部介入条件成立或自动买入通知。")
                    .setPositiveButton("查看首只股票") { _, _ ->
                        openStock(first.optString("code"))
                    }
                    .setNegativeButton("知道了", null)
                    .create().also { it.show() }
            }
        }
    }

    // Immediate foreground check; WorkManager also polls periodically in background.
    private fun checkNewResearchReports() {
        executor.execute {
            val response = runCatching { request("/api/tasks") }.getOrNull() ?: return@execute
            if (!response.optBoolean("ok")) return@execute
            val rows = response.optJSONArray("items") ?: return@execute
            val observed = mutableMapOf<String, String>()
            val changed = mutableListOf<String>()
            val previous = prefs.getString("notified_research_versions", null)
            val old = runCatching { JSONObject(previous.orEmpty()) }.getOrElse { JSONObject() }
            for (i in 0 until rows.length()) {
                val task = rows.optJSONObject(i) ?: continue
                val id = task.optString("id")
                if (id !in notifyTaskIds) continue
                val report = task.optJSONObject("latest_report") ?: continue
                val reportId = report.optString("id")
                if (reportId.isBlank()) continue
                observed[id] = reportId
                if (previous != null && old.optString(id) != reportId) {
                    changed.add(task.optString("title", id))
                }
            }
            if (observed.isEmpty()) return@execute
            val updated = JSONObject()
            val oldKeys = old.keys()
            while (oldKeys.hasNext()) {
                val id = oldKeys.next()
                updated.put(id, old.optString(id))
            }
            for ((id, reportId) in observed) updated.put(id, reportId)
            val permissionGranted = Build.VERSION.SDK_INT < 33 ||
                checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
            // Keep changed report IDs pending until Android permits notifications.
            if (changed.isNotEmpty() && (!permissionGranted || !NotificationManagerCompat.from(this).areNotificationsEnabled())) return@execute
            if (!prefs.edit().putString("notified_research_versions", updated.toString()).commit()) return@execute
            if (changed.isNotEmpty()) runOnUiThread {
                if (!isDestroyed) showResearchNotification(changed)
            }
        }
    }
    private fun showResearchNotification(changed: List<String>) {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) return
        val manager = getSystemService(NOTIFICATION_SERVICE) as NotificationManager
        val channel = "robin_research_updates"
        if (Build.VERSION.SDK_INT >= 26) {
            manager.createNotificationChannel(NotificationChannel(channel, "股票研究报告更新", NotificationManager.IMPORTANCE_DEFAULT))
        }
        val target = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
            putExtra("open_research", true)
        }
        val pending = PendingIntent.getActivity(this, 991, target,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        val detail = changed.distinct().joinToString("、")
        manager.notify(991, NotificationCompat.Builder(this, channel)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("股票助手有新研究报告")
            .setContentText(detail)
            .setStyle(NotificationCompat.BigTextStyle().bigText(detail))
            .setContentIntent(pending).setAutoCancel(true).build())
    }
    override fun onPause() {
        isForeground = false
        stopSignalFollowUp()
        stopEntryAlertPolling()
        stopHomeAutoRefresh()
        stopWatchlistFollowUp()
        super.onPause()
    }
    override fun onDestroy() {
        cancelScrollRestore()
        stopSignalFollowUp()
        stopEntryAlertPolling()
        stopHomeAutoRefresh()
        stopWatchlistFollowUp()
        updatePollTask?.let { updateHandler.removeCallbacks(it) }
        executor.shutdownNow()
        super.onDestroy()
    }
    @Deprecated("Legacy back handling")
    override fun onBackPressed() {
        if (stockDetailOpen && currentTab == 2) {
            stockDetailOpen = false; showTab(stockReturnTab)
        } else if (currentTab != 0) showTab(0) else super.onBackPressed()
    }
    private fun showTab(index: Int) {
        pageScrollMemory.rememberCurrent(scroller.scrollY)
        cancelScrollRestore()
        stopSignalFollowUp()
        stopHomeAutoRefresh()
        stopWatchlistFollowUp()
        taskRefreshAction = null
        watchlistRefreshAction = null
        homeMarketStatus = null
        homeCandidatesBox = null
        homeSignalStatus = null
        homeSignalItems = null
        homeEntryMonitorStatus = null
        homeEntryMonitorDetails = null
        overviewBox = null
        sectorBox = null
        currentTab = index; pageGeneration++; root.removeAllViews(); nav.removeAllViews(); scroller.scrollTo(0, 0)
        val restoreScrollY = pageScrollMemory.activate(pageScrollKey(index))
        val tabs = listOf("首页", "自选", "研究", "验证")
        tabs.forEachIndexed { i, title ->
            val item = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL; gravity = Gravity.CENTER; setPadding(dp(2), dp(9), dp(2), dp(8))
                contentDescription = title; isSelected = i == index
                addView(NavIcon(i, if (i == index) red else muted), LinearLayout.LayoutParams(dp(24), dp(24)))
                addView(label(title, 12f, i == index).apply { setTextColor(if (i == index) red else muted); gravity = Gravity.CENTER })
                setOnClickListener {
                    if (currentTab != i || stockDetailOpen) {
                        stockDetailOpen = false; showTab(i)
                    }
                }
            }
            nav.addView(item, LinearLayout.LayoutParams(0, -2, 1f))
        }
        root.addView(label(if (index == 0) "Robin 股票助手" else if (index == 2 && stockDetailOpen) "个股详情" else tabs[index], 26f, true))
        root.addView(label(when(index) {
            0 -> "看市场 · 等确认 · 留记录"
            1 -> "我的关注 · 保存在本机"
            2 -> if (stockDetailOpen) "研究理由 · 分钟走势" else "每日成果 · 历史报告 · 资金观察"
            else -> "成功率与收益 · 学习记录 · 历史验证"
        }, 13f).apply { setPadding(0, 0, 0, dp(18)) })
        when (index) { 0 -> home(); 1 -> watchlist(); 2 -> if (stockDetailOpen) minuteCard() else research(); else -> validation() }
        restoreScrollPosition(restoreScrollY)
    }

    private fun pageScrollKey(index: Int): String = when (index) {
        0 -> "home"
        1 -> "watchlist"
        2 -> if (stockDetailOpen) "stock:$selectedCode" else "research:$researchSection"
        else -> "validation:$validationSection"
    }

    private fun cancelScrollRestore() {
        scrollRestoreListener?.let { root.removeOnLayoutChangeListener(it) }
        scrollRestoreTimeout?.let { updateHandler.removeCallbacks(it) }
        scrollRestoreListener = null
        scrollRestoreTimeout = null
    }

    private fun restoreScrollPosition(targetY: Int) {
        if (targetY <= 0) return
        lateinit var listener: View.OnLayoutChangeListener
        lateinit var timeout: Runnable
        fun settle(force: Boolean) {
            val maxScroll = (root.height - scroller.height).coerceAtLeast(0)
            if (!force && maxScroll < targetY) return
            scroller.scrollTo(0, targetY.coerceAtMost(maxScroll))
            root.removeOnLayoutChangeListener(listener)
            updateHandler.removeCallbacks(timeout)
            if (scrollRestoreListener === listener) scrollRestoreListener = null
            if (scrollRestoreTimeout === timeout) scrollRestoreTimeout = null
        }
        listener = View.OnLayoutChangeListener { _, _, _, _, _, _, _, _, _ -> settle(false) }
        timeout = Runnable { settle(true) }
        scrollRestoreListener = listener
        scrollRestoreTimeout = timeout
        root.addOnLayoutChangeListener(listener)
        scroller.post { settle(false) }
        updateHandler.postDelayed(timeout, 5_000L)
    }

    private fun requestAbsolute(url: String): JSONObject {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.connectTimeout = 12000; conn.readTimeout = 25000
        conn.setRequestProperty("Accept", "application/vnd.github+json")
        conn.setRequestProperty("User-Agent", "Robin-Stock-Assistant/" + appVersionName)
        try {
            if (conn.responseCode !in 200..299) error("HTTP ${conn.responseCode}")
            return JSONObject(conn.inputStream.bufferedReader().use { it.readText() })
        } finally { conn.disconnect() }
    }
    private fun versionParts(value: String): List<Int> {
        val clean = value.trim().removePrefix("v").substringBefore("-")
        val parts = clean.split(".").map { token -> token.filter { it.isDigit() }.toIntOrNull() ?: 0 }
        return List(3) { index -> parts.getOrElse(index) { 0 } }
    }
    private fun isNewerVersion(latest: String, current: String): Boolean {
        val a = versionParts(latest); val b = versionParts(current)
        for (i in 0..2) {
            if (a[i] != b[i]) return a[i] > b[i]
        }
        return false
    }
    private fun checkForUpdate(status: TextView) {
        status.text = "正在检查正式版本…"
        executor.execute {
            val result = runCatching {
                requestAbsolute("https://api.github.com/repos/kevinqdmagic-png/Robin-Stock-Assistant/releases/latest")
            }
            runOnUiThread {
                if (isDestroyed) return@runOnUiThread
                val release = result.getOrNull()
                if (release == null) {
                    val missingRelease = result.exceptionOrNull()?.message?.contains("404") == true
                    status.text = if (missingRelease) "目前还没有可升级的固定签名正式版。" else "检查更新失败，请稍后再试。"
                    return@runOnUiThread
                }
                val latest = release.optString("tag_name").removePrefix("v").ifBlank { release.optString("name") }
                if (latest.isBlank()) {
                    status.text = "版本信息异常，未执行更新。"; return@runOnUiThread
                }
                if (!isNewerVersion(latest, appVersionName)) {
                    status.text = "当前 ${appVersionName} 已是最新版。"
                    return@runOnUiThread
                }
                val assets = release.optJSONArray("assets") ?: JSONArray()
                val apk = (0 until assets.length()).mapNotNull { assets.optJSONObject(it) }
                    .firstOrNull { it.optString("name").endsWith(".apk", ignoreCase = true) }
                val url = apk?.optString("browser_download_url").orEmpty()
                if (url.isBlank()) {
                    status.text = "发现 $latest，但正式 APK 尚未发布。"; return@runOnUiThread
                }
                val digest = apk?.optString("digest").orEmpty()
                    .removePrefix("sha256:").trim().lowercase()
                val notes = release.optString("body").trim().take(1200)
                AlertDialog.Builder(this)
                    .setTitle("发现新版本 $latest")
                    .setMessage("当前版本：${appVersionName}\n\n" +
                        (if (notes.isBlank()) "本次更新已发布。" else notes))
                    .setNegativeButton("稍后", null)
                    .setPositiveButton("下载更新") { _, _ ->
                        startUpdateDownload(url, latest, digest, status)
                    }
                    .show()
                status.text = "发现新版本 $latest，可手动下载升级。"
            }
        }
    }
    private fun startUpdateDownload(url: String, version: String, expectedSha256: String, status: TextView?) {
        val manager = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
        val fileName = "Robin-Stock-Assistant-$version.apk"
        val request = DownloadManager.Request(Uri.parse(url))
            .setTitle("Robin 股票助手 $version")
            .setDescription("正在下载更新")
            .setMimeType("application/vnd.android.package-archive")
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
            .setAllowedOverMetered(true)
            .setAllowedOverRoaming(false)
            .setDestinationInExternalFilesDir(this, Environment.DIRECTORY_DOWNLOADS, fileName)
        val id = manager.enqueue(request)
        prefs.edit()
            .putLong("pending_update_download_id", id)
            .putString("pending_update_sha256", expectedSha256)
            .putString("pending_update_version", version)
            .putBoolean("pending_update_permission_prompted", false)
            .apply()
        status?.text = "正在下载 $version… 下载完成后会调出系统更新界面。"
        pollUpdateDownload(id, status)
    }
    private fun pollUpdateDownload(id: Long, status: TextView?) {
        updatePollTask?.let { updateHandler.removeCallbacks(it) }
        val task = object : Runnable {
            override fun run() {
                val manager = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
                val cursor = manager.query(DownloadManager.Query().setFilterById(id))
                val state = cursor.use {
                    if (!it.moveToFirst()) null
                    else Pair(
                        it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS)),
                        it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_REASON))
                    )
                }
                when (state?.first) {
                    DownloadManager.STATUS_SUCCESSFUL -> {
                        updatePollTask = null
                        verifyAndInstallUpdate(id, status)
                    }
                    DownloadManager.STATUS_FAILED -> {
                        updatePollTask = null
                        status?.text = "更新下载失败（${state.second}），请稍后重新检查。"
                        clearPendingUpdate()
                    }
                    else -> updateHandler.postDelayed(this, 1200)
                }
            }
        }
        updatePollTask = task
        updateHandler.post(task)
    }
    private fun sha256(uri: Uri): String {
        val digest = MessageDigest.getInstance("SHA-256")
        contentResolver.openInputStream(uri)?.use { input ->
            val buffer = ByteArray(8192)
            while (true) {
                val count = input.read(buffer)
                if (count <= 0) break
                digest.update(buffer, 0, count)
            }
        } ?: error("无法读取已下载 APK")
        return digest.digest().joinToString("") { byte -> "%02x".format(byte) }
    }
    private fun verifyAndInstallUpdate(id: Long, status: TextView?) {
        val manager = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
        val uri = manager.getUriForDownloadedFile(id)
        if (uri == null) {
            status?.text = "下载文件不可用，请重新检查更新。"; clearPendingUpdate(); return
        }
        val expected = prefs.getString("pending_update_sha256", "").orEmpty().lowercase()
        status?.text = if (expected.isBlank()) "下载完成，正在准备系统更新…" else "下载完成，正在校验安装包…"
        executor.execute {
            val verified = runCatching {
                expected.isBlank() || sha256(uri).equals(expected, ignoreCase = true)
            }.getOrDefault(false)
            runOnUiThread {
                if (!verified) {
                    status?.text = "安装包校验失败，已停止更新。"
                    clearPendingUpdate()
                    return@runOnUiThread
                }
                openPackageInstaller(id, status)
            }
        }
    }
    private fun openPackageInstaller(id: Long, status: TextView?) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !packageManager.canRequestPackageInstalls()) {
            val alreadyPrompted = prefs.getBoolean("pending_update_permission_prompted", false)
            status?.text = "请在系统设置中允许“Robin股票助手”安装未知应用，然后返回继续。"
            if (!alreadyPrompted) {
                prefs.edit().putBoolean("pending_update_permission_prompted", true).apply()
                startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:$packageName")))
            }
            return
        }
        val manager = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
        val uri = manager.getUriForDownloadedFile(id)
        if (uri == null) {
            status?.text = "安装包不可用，请重新下载。"; clearPendingUpdate(); return
        }
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        status?.text = "请在 Android 系统界面点击“更新”。"
        startActivity(intent)
        clearPendingUpdate()
    }
    private fun resumePendingUpdateIfReady() {
        val id = prefs.getLong("pending_update_download_id", -1L)
        if (id <= 0) return
        val manager = getSystemService(DOWNLOAD_SERVICE) as DownloadManager
        val cursor = manager.query(DownloadManager.Query().setFilterById(id))
        val state = cursor.use {
            if (!it.moveToFirst()) null else it.getInt(it.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS))
        }
        if (state == DownloadManager.STATUS_SUCCESSFUL) verifyAndInstallUpdate(id, updateStatusView)
        else if (state == DownloadManager.STATUS_FAILED) clearPendingUpdate()
    }
    private fun clearPendingUpdate() {
        prefs.edit()
            .remove("pending_update_download_id")
            .remove("pending_update_sha256")
            .remove("pending_update_version")
            .remove("pending_update_permission_prompted")
            .apply()
    }

    private fun pctText(value: Double): String =
        if (!value.isFinite()) "—" else String.format(java.util.Locale.CHINA, "%+.2f%%", value)
    private fun numText(value: Double, digits: Int = 2): String =
        if (!value.isFinite()) "—" else String.format(java.util.Locale.CHINA, "%.${digits}f", value)
    private fun trendColor(value: Double) = if (!value.isFinite() || value == 0.0) muted else if (value > 0) red else green
    private fun textRow(parent: LinearLayout, left: String, right: String, pct: Double = Double.NaN) {
        val row = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL; setPadding(0, dp(7), 0, dp(7)) }
        row.addView(label(left, 14f, true), LinearLayout.LayoutParams(0, -2, 1f))
        row.addView(label(right, 14f, true).apply { setTextColor(trendColor(pct)); gravity = Gravity.END })
        parent.addView(row)
    }
    private fun home() {
        val market = card("市场概览")
        val status = label("正在读取行情…", 12f); market.addView(status)
        val indices = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }; market.addView(indices)
        val candidates = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        homeMarketStatus = status; homeCandidatesBox = candidates; overviewBox = indices
        market.addView(action("刷新市场") { loadMarket(status, candidates); loadOverview(indices) })
        val sectors = card("板块强弱")
        val switcher = LinearLayout(this)
        switcher.addView(action("行业板块") { sectorKind = "industry"; renderSectors() }, LinearLayout.LayoutParams(0, -2, 1f))
        switcher.addView(action("概念板块") { sectorKind = "concept"; renderSectors() }, LinearLayout.LayoutParams(0, -2, 1f))
        sectors.addView(switcher)
        val sectorItems = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        sectors.addView(sectorItems); sectorItems.addView(label("正在读取板块…", 12f)); sectorBox = sectorItems
        val monitorCard = card("推荐股建仓条件监控")
        val monitorStatus = label("正在核验当日推荐股…", 13f)
        val monitorDetails = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        homeEntryMonitorStatus = monitorStatus
        homeEntryMonitorDetails = monitorDetails
        monitorCard.addView(monitorStatus)
        monitorCard.addView(monitorDetails)
        monitorCard.addView(label("提醒分级：①价格区间 ②量价与板块部分确认。竞价、市场全量、证券状态及真实可成交性未核实前，不提示全部达成。", 12f))
        monitorCard.addView(action("刷新建仓条件") {
            if (!entryAlertChecking) monitorStatus.text = "正在重新核验建仓条件…"
            checkEntryAlerts()
        })
        val signalCard = card("买点观察")
        val signalStatus = label("正在扫描观察信号…", 16f, true)
        val signalItems = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        homeSignalStatus = signalStatus; homeSignalItems = signalItems
        signalCard.addView(signalStatus)
        signalCard.addView(label("低位首次启动 · 分歧转一致 · 超跌转强", 12f))
        signalCard.addView(signalItems)
        signalCard.addView(action("刷新买点观察") { loadSignals(signalStatus, signalItems, waitFresh = true) })
        val pool = card("动态候选")
        pool.addView(label("全市场入口 · 量价初筛 · 点击查看分时", 12f)); pool.addView(candidates)
        val settings = card("设置 / 关于")
        settings.addView(label("Robin 股票助手  ${appVersionName}", 15f, true))
        val updateStatus = label("不会自动检查更新；需要时手动检查。", 12f)
        updateStatusView = updateStatus
        settings.addView(updateStatus)
        settings.addView(action("检查更新") { checkForUpdate(updateStatus) })
        settings.addView(label("更新包由 Android 系统验证签名。首次从旧测试签名迁移到固定正式签名时，可能需要一次重新安装。", 11f))
        market.addView(label("全App时间统一为北京时间（UTC+8）；交易时段候选约30秒、指数和买点约90秒刷新，以行情源时间为准。", 11f))
        loadMarket(status, candidates); loadOverview(indices); loadSignals(signalStatus, signalItems)
        startHomeAutoRefresh()
    }
    private fun loadOverview(box: LinearLayout) {
        fetch("/api/overview") { data, _ ->
            if (data == null || !data.optBoolean("ok")) {
                if (box.childCount == 0) box.addView(label("指数与板块暂不可用，点击刷新重试。", 12f))
                sectorBox?.let { if (it.childCount <= 1) { it.removeAllViews(); it.addView(label("板块数据暂不可用", 12f)) } }
                return@fetch
            }
            overviewData = data
            val session = data.optJSONObject("session")
            homeIsLive = session?.optBoolean("is_live") == true
            homeSessionCode = session?.optString("code").orEmpty()
            homeSessionDate = session?.optString("date").orEmpty().ifBlank {
                java.time.ZonedDateTime.now(java.time.ZoneId.of("Asia/Shanghai")).toLocalDate().toString()
            }
            box.removeAllViews()
            box.addView(label(data.optJSONObject("session")?.optString("label").orEmpty() +
                if (data.optBoolean("stale")) " · 缓存已过期" else if (!homeIsLive) " · 显示最近可用行情" else " · 候选30秒刷新", 12f))
            val rows = data.optJSONArray("indices") ?: JSONArray()
            val byCode = (0 until rows.length()).mapNotNull { rows.optJSONObject(it) }.associateBy { it.optString("code") }
            val ordered = listOf("000001", "399001", "399006", "000688").mapNotNull { byCode[it] }
            for (start in ordered.indices step 2) {
                val row = LinearLayout(this)
                ordered.drop(start).take(2).forEach { x ->
                    val tile = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; setPadding(0, dp(6), dp(8), dp(8)) }
                    val pct = x.optDouble("pct")
                    tile.addView(label(x.optString("name"), 12f))
                    tile.addView(label(numText(x.optDouble("price")), 21f, true).apply { setTextColor(trendColor(pct)) })
                    tile.addView(label(pctText(pct), 13f, true).apply { setTextColor(trendColor(pct)) })
                    row.addView(tile, LinearLayout.LayoutParams(0, -2, 1f))
                }
                box.addView(row)
            }
            val times = ordered.map { it.optString("as_of").takeIf { time -> time.isNotBlank() && time != "null" } }
            val time = times.filterNotNull().minOrNull()
            box.addView(label("指数数据：${time ?: "时间待核验"} · 北京时间", 11f))
            if (data.optString("status") == "partial") box.addView(label("部分指数或板块暂不可用，已保留可用部分。", 11f))
            renderSectors()
        }
    }
    private fun renderSectors() {
        val box = sectorBox ?: return
        box.removeAllViews()
        val board = overviewData?.optJSONObject(sectorKind)
        val kindLabel = if (sectorKind == "industry") "行业" else "概念"
        var count = 0
        for (side in listOf("strong", "weak")) {
            val rows = board?.optJSONArray(side) ?: JSONArray()
            box.addView(label("$kindLabel · " + if (side == "strong") "领涨" else "领跌", 12f, true))
            for (i in 0 until minOf(3, rows.length())) {
                val x = rows.optJSONObject(i) ?: continue
                val pct = x.optDouble("pct")
                textRow(box, x.optString("name"), pctText(pct), pct)
                val leader = x.optString("leader").takeIf { it.isNotBlank() && it != "null" }
                if (side == "strong" && leader != null)
                    box.addView(label("领涨股 $leader · ${pctText(x.optDouble("leader_pct"))}", 11f))
                count++
            }
        }
        if (count == 0) box.addView(label("当前板块数据暂不可用，请刷新市场。", 12f))
        box.addView(label("板块可重叠，涨跌幅不能相加；来源：东方财富公开行情。", 11f))
    }

    private fun startHomeAutoRefresh() {
        stopHomeAutoRefresh()
        if (!isForeground || currentTab != 0) return
        val task = object : Runnable {
            override fun run() {
                if (!isForeground || currentTab != 0) return
                val status = homeMarketStatus ?: return
                val box = homeCandidatesBox ?: return
                val clock = java.time.ZonedDateTime.now(java.time.ZoneId.of("Asia/Shanghai"))
                val decision = MarketRefreshPolicy.decide(
                    dayOfWeek = clock.dayOfWeek.value,
                    hour = clock.hour,
                    minute = clock.minute,
                    currentDate = clock.toLocalDate().toString(),
                    sessionDate = homeSessionDate,
                    sessionCode = homeSessionCode,
                    serverSaysLive = homeIsLive,
                    refreshTick = refreshTick,
                )
                homeRefreshCounter++
                if (decision.clockOpen) {
                    loadLiveCandidates(box)
                    if (homeRefreshCounter % 3 == 0) {
                        overviewBox?.let { loadOverview(it) }
                        loadMarket(status, box)
                        val signalStatus = homeSignalStatus
                        val signalItems = homeSignalItems
                        if (signalStatus != null && signalItems != null) loadSignals(signalStatus, signalItems)
                    }
                } else if (decision.refreshOverview) {
                    overviewBox?.let { loadOverview(it) }
                    loadMarket(status, box)
                }
                homeRefreshHandler.postDelayed(this, autoRefreshMs)
            }
        }
        homeRefreshTask = task
        homeRefreshHandler.postDelayed(task, autoRefreshMs)
    }

    private fun stopHomeAutoRefresh() {
        homeRefreshTask?.let { homeRefreshHandler.removeCallbacks(it) }
        homeRefreshTask = null
    }
    private fun stopWatchlistFollowUp() {
        watchlistFollowUpTask?.let { updateHandler.removeCallbacks(it) }
        watchlistFollowUpTask = null
    }
    private fun watchlist() {
        val watchlistGeneration = pageGeneration
        val intro = card("研究自选")
        intro.addView(label("自选直接显示价格、涨跌幅、量比和换手；点股票仍可查看研究理由与分时。", 13f))
        val status = label("正在核对最新研究…", 12f); intro.addView(status)
        val quoteStatus = label("行情：正在读取…", 12f); intro.addView(quoteStatus)
        val stockBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        card("添加自选").apply {
            val input = codeInput(); addView(input)
            addView(action("加入自选") { checked(input) { saveWatch(it); showTab(1) } })
        }
        root.addView(stockBox)

        val savedQuoteArray = runCatching {
            JSONArray(prefs.getString("watchlist_quote_cache", "[]") ?: "[]")
        }.getOrDefault(JSONArray())
        var quoteMap: Map<String, JSONObject> =
            (0 until savedQuoteArray.length()).mapNotNull { savedQuoteArray.optJSONObject(it) }
                .associateBy { it.optString("code").takeLast(6) }
        var localQuoteSavedAt = prefs.getLong("watchlist_quote_cache_saved_at", 0L)
        if (quoteMap.isNotEmpty()) {
            val age = WatchlistQuotePolicy.ageSeconds(
                localQuoteSavedAt, System.currentTimeMillis()
            )
            quoteStatus.text = "行情：本地缓存 · ${WatchlistQuotePolicy.ageText(age)}，正在后台刷新…"
        }

        fun persistQuotes() {
            if (quoteMap.isEmpty()) {
                localQuoteSavedAt = 0L
                prefs.edit().remove("watchlist_quote_cache")
                    .remove("watchlist_quote_cache_saved_at").apply()
                return
            }
            val rows = JSONArray()
            quoteMap.values.forEach { rows.put(it) }
            prefs.edit()
                .putString("watchlist_quote_cache", rows.toString())
                .putLong("watchlist_quote_cache_saved_at", localQuoteSavedAt)
                .apply()
        }

        fun render() {
            stockBox.removeAllViews()
            val codes = watchCodes()
            status.text = (if (catalogOffline) "本机研究档案 · " else "已同步研究 · ") + "${codes.size} 只自选"
            if (codes.isEmpty()) stockBox.addView(label("还没有自选股。输入代码添加，或从下方研究清单选择。"))
            codes.forEach { code ->
                val stock = researchStock(code)
                val quote = quoteMap[code]
                val displayName = quote?.optString("name")?.takeIf { it.isNotBlank() }
                    ?: stock?.optString("name")?.takeIf { it.isNotBlank() }
                    ?: "股票"
                val item = LinearLayout(this).apply {
                    orientation = LinearLayout.VERTICAL; setPadding(dp(16), dp(12), dp(16), dp(14))
                    background = surface(panelColor)
                    setOnClickListener { openStock(code) }
                }

                val header = LinearLayout(this).apply { gravity = Gravity.CENTER_VERTICAL }
                header.addView(label("$displayName  $code", 20f, true), LinearLayout.LayoutParams(0, -2, 1f))
                if (quote != null) {
                    val pct = quote.optDouble("pct", Double.NaN)
                    header.addView(label(pctText(pct), 18f, true).apply {
                        setTextColor(trendColor(pct)); gravity = Gravity.END
                    })
                }
                item.addView(header)

                if (quote != null) {
                    val price = quote.optDouble("price", Double.NaN)
                    val volumeRatio = quote.optDouble("volume_ratio", Double.NaN)
                    val turnover = quote.optDouble("turnover", Double.NaN)
                    item.addView(label(
                        "¥${numText(price)}  ·  量比 ${numText(volumeRatio)}  ·  换手 ${numText(turnover)}%",
                        13f
                    ).apply { setTextColor(ink) })
                } else {
                    item.addView(label("行情读取中…", 12f))
                }

                if (stock != null) {
                    item.addView(label("${roleName(stock)} · ${stock.optString("sector")}", 12f))
                    item.addView(label(stockHistory(stock).firstOrNull()?.optString("reason").orEmpty(), 14f).apply { setTextColor(ink) })
                } else item.addView(label("手动自选 · 暂无已归档的推荐理由", 12f))

                val row = LinearLayout(this)
                row.addView(action("推荐理由 / 分时") { openStock(code) }, LinearLayout.LayoutParams(0, -2, 1f))
                row.addView(action("移除") {
                    prefs.edit().putString("watchlist", watchCodes().filter { it != code }.joinToString(",")).apply()
                    quoteMap = quoteMap - code
                    render()
                }, LinearLayout.LayoutParams(0, -2, 1f))
                item.addView(row)
                stockBox.addView(item, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(12) })
            }
        }

        fun scheduleFollowUp(refreshing: Boolean, alreadyFollowed: Boolean, action: () -> Unit) {
            if (!WatchlistQuotePolicy.shouldRunFollowUp(
                    refreshing, alreadyFollowed, isForeground, currentTab,
                    watchlistGeneration, pageGeneration
                )) return
            val task = Runnable {
                watchlistFollowUpTask = null
                if (isForeground && currentTab == 1 && pageGeneration == watchlistGeneration) action()
            }
            watchlistFollowUpTask = task
            updateHandler.postDelayed(task, 2500L)
        }

        fun refreshQuotes(followUp: Boolean = false) {
            stopWatchlistFollowUp()
            watchlistLastRequestElapsedMs = SystemClock.elapsedRealtime()
            val codes = watchCodes()
            if (codes.isEmpty()) {
                quoteStatus.text = "行情：暂无自选"
                quoteMap = emptyMap()
                persistQuotes()
                render()
                return
            }
            quoteStatus.text = if (quoteMap.isEmpty()) "行情：正在读取…" else {
                val age = WatchlistQuotePolicy.ageSeconds(
                    localQuoteSavedAt, System.currentTimeMillis()
                )
                "行情：本地缓存 · ${WatchlistQuotePolicy.ageText(age)}，正在刷新…"
            }
            fetch("/api/quotes?codes=${codes.joinToString(",")}") { data, _ ->
                if (data == null || !data.optBoolean("ok")) {
                    val warming = data?.optBoolean("refreshing") == true
                    quoteStatus.text = when {
                        warming && !followUp -> "行情：首次数据准备中，正在自动跟进…"
                        warming -> "行情准备仍未完成，稍后点“刷新行情”重试。"
                        quoteMap.isEmpty() -> "行情暂不可用，稍后点“刷新行情”重试。"
                        else -> {
                        val age = WatchlistQuotePolicy.ageSeconds(
                            localQuoteSavedAt, System.currentTimeMillis()
                        )
                        "行情：网络暂不可用 · 暂用本地缓存（${WatchlistQuotePolicy.ageText(age)}）"
                        }
                    }
                    render()
                    scheduleFollowUp(warming, followUp) { refreshQuotes(true) }
                    return@fetch
                }
                val rows = data.optJSONArray("items") ?: JSONArray()
                val merged = quoteMap.toMutableMap()
                for (i in 0 until rows.length()) {
                    val row = rows.optJSONObject(i) ?: continue
                    val code = row.optString("code").takeLast(6)
                    if (code.length == 6) merged[code] = row
                }
                quoteMap = merged
                val refreshing = data.optBoolean("refreshing")
                val age = data.optInt("cache_age_sec", 0)
                val serverSavedAt = (System.currentTimeMillis() - age.toLong() * 1_000L).coerceAtLeast(1L)
                localQuoteSavedAt = if (data.optString("status") == "ok" && rows.length() >= codes.size) {
                    serverSavedAt
                } else {
                    listOfNotNull(localQuoteSavedAt.takeIf { it > 0L }, serverSavedAt).minOrNull()
                        ?: serverSavedAt
                }
                persistQuotes()
                quoteStatus.text = when {
                    refreshing -> "行情：服务器缓存 · ${WatchlistQuotePolicy.ageText(age.toLong())}，后台更新中…"
                    data.optString("status") == "partial" -> {
                        val oldest = WatchlistQuotePolicy.ageSeconds(localQuoteSavedAt, System.currentTimeMillis())
                        "行情：部分股票暂缺 · 最旧本地数据 ${WatchlistQuotePolicy.ageText(oldest)}"
                    }
                    else -> "行情：${data.optString("time_cn")} · 北京时间"
                }
                render()
                scheduleFollowUp(refreshing, followUp) { refreshQuotes(true) }
            }
        }

        watchlistRefreshAction = { refreshQuotes() }

        val refreshRow = LinearLayout(this)
        refreshRow.addView(action("刷新行情") { refreshQuotes() }, LinearLayout.LayoutParams(0, -2, 1f))
        refreshRow.addView(action("刷新研究理由") { refreshCatalog { render() } }, LinearLayout.LayoutParams(0, -2, 1f))
        intro.addView(refreshRow)

        render()
        refreshQuotes()
        refreshCatalog { render() }

        val restore = card("过去研究清单")
        val choices = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; visibility = View.GONE }
        val toggle = action("展开清单，选择重新加入") { }
        toggle.setOnClickListener {
            choices.visibility = if (choices.visibility == View.VISIBLE) View.GONE else View.VISIBLE
            choices.removeAllViews()
            val rows = stockCatalog.optJSONArray("items") ?: JSONArray()
            for (i in 0 until rows.length()) {
                val stock = rows.getJSONObject(i); val code = stock.optString("code")
                choices.addView(action("${stock.optString("name")} $code · ${roleName(stock)}") {
                    saveWatch(code); render(); refreshQuotes()
                })
            }
        }
        restore.addView(toggle); restore.addView(choices)
    }
    private fun renderStockReason(parent: LinearLayout, code: String) {
        parent.removeAllViews()
        val stock = researchStock(code)
        if (stock == null) {
            parent.addView(label(if (validCode.matches(code)) "这只股票暂无已归档的推荐理由。" else "选择股票后可查看推荐理由。", 13f)); return
        }
        val history = stockHistory(stock)
        val first = history.firstOrNull() ?: return
        val latest = history.last()
        parent.addView(label("${stock.optString("name")} · ${roleName(stock)}", 18f, true))
        parent.addView(label("${stock.optString("sector")} · 首次研究 ${first.optString("date")} · 最近记录 ${latest.optString("date")}", 12f))
        parent.addView(label("最初为何关注", 15f, true))
        parent.addView(label(first.optString("reason"), 15f).apply { setTextColor(ink); setTextIsSelectable(true) })
        parent.addView(label("${if (catalogOffline) "本机档案 · " else ""}${latest.optString("evidence_status")}", 12f))
        if (latest.optString("fact_note").isNotBlank()) parent.addView(label("最近核验：${latest.optString("fact_note")}", 14f).apply { setTextColor(ink) })
        parent.addView(label("继续验证", 15f, true))
        val checks = latest.optJSONArray("validation") ?: JSONArray()
        for (i in 0 until checks.length()) parent.addView(label("• ${checks.optString(i)}", 14f))
        parent.addView(label("下调关注的条件：${latest.optString("risk")}", 14f))
        parent.addView(label(stockCatalog.optString("notice"), 12f))
        val records = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; visibility = View.GONE }
        val toggle = action("展开 ${history.size} 条研究记录与来源") { }
        toggle.setOnClickListener {
            records.visibility = if (records.visibility == View.VISIBLE) View.GONE else View.VISIBLE
            toggle.text = if (records.visibility == View.VISIBLE) "收起研究记录" else "展开 ${history.size} 条研究记录与来源"
        }
        history.asReversed().forEach { entry ->
            records.addView(label("${entry.optString("date")} · ${entry.optString("title")}", 15f, true))
            records.addView(label(entry.optString("reason"), 14f).apply { setTextColor(ink) })
            records.addView(label(entry.optString("evidence_status") + "\n" + entry.optString("fact_note"), 12f))
            val validation = entry.optJSONArray("validation") ?: JSONArray()
            for (i in 0 until validation.length()) records.addView(label("• ${validation.optString(i)}", 13f))
            records.addView(label("下调关注：${entry.optString("risk")}", 13f))
            val sources = entry.optJSONArray("sources") ?: JSONArray()
            for (i in 0 until sources.length()) records.addView(label(sources.optString(i), 11f).apply {
                setTextIsSelectable(true); autoLinkMask = android.text.util.Linkify.WEB_URLS
            })
        }
        parent.addView(toggle); parent.addView(records)
        parent.addView(action("查看关联研究全文") {
            researchCode = code; researchStockName = stock.optString("name"); researchTask = ""; researchTaskTitle = ""; openResearchArchive()
        })
    }
    private fun minuteCard() {
        val minute = card("个股研究与分时")
        val title = label("选择股票查看走势", 17f, true); minute.addView(title)
        val input = codeInput(); input.setText(selectedCode); minute.addView(input)
        val status = label("输入代码，或从自选和动态候选进入。", 12f)
        val chart = MinuteChart()
        val reason = card("推荐理由与研究记录")
        val reasonBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }; reason.addView(reasonBox)
        val chartCard = card("分钟走势")
        val row = LinearLayout(this)
        fun load(code: String) {
            selectedCode = code; prefs.edit().putString("selected", code).apply()
            title.text = "$code · 分时"; status.text = "正在读取分钟数据…"; chart.setBars(JSONArray())
            val requestId = ++minuteGeneration
            renderStockReason(reasonBox, code)
            refreshCatalog { if (requestId == minuteGeneration) renderStockReason(reasonBox, code) }
            fetch("/api/stocks/$code/minute") { data, error ->
                if (requestId != minuteGeneration) return@fetch
                val bars = data?.optJSONArray("bars") ?: JSONArray()
                if (data == null || !data.optBoolean("ok") || bars.length() == 0) {
                    status.text = "分时暂不可用，请稍后刷新。" + (error?.let { "\n$it" } ?: "")
                } else {
                    chart.setBars(bars)
                    status.text = "最后数据：${bars.optJSONObject(bars.length()-1)?.optString("time")}\n收盘后显示历史走势；当前为手动刷新。"
                }
            }
        }
        row.addView(action("查看 / 刷新") { checked(input) { load(it) } }, LinearLayout.LayoutParams(0, -2, 1f))
        row.addView(action("加入自选") { checked(input) { saveWatch(it) } }, LinearLayout.LayoutParams(0, -2, 1f))
        minute.addView(row); chartCard.addView(status); chartCard.addView(chart, LinearLayout.LayoutParams(-1, dp(320)))
        if (validCode.matches(selectedCode)) load(selectedCode) else renderStockReason(reasonBox, "")
    }
    private fun stopSignalFollowUp() {
        signalFollowUpTask?.let { signalRefreshHandler.removeCallbacks(it) }
        signalFollowUpTask = null
    }
    private fun loadSignals(status: TextView, box: LinearLayout, waitFresh: Boolean = false, followUps: Int = 0) {
        stopSignalFollowUp()
        status.text = if (waitFresh) "正在等待后台完成新一轮扫描…" else "正在扫描观察信号…"
        box.removeAllViews()
        val endpoint = "/api/signals?limit=8" + if (waitFresh) "&wait_fresh=true" else ""
        fetch(endpoint) { data, error ->
            box.removeAllViews()
            if (data == null || !data.optBoolean("ok")) {
                status.text = "信号扫描暂不可用，请稍后刷新。"
                box.addView(label(error ?: "后台正在准备分钟数据。", 12f))
                return@fetch
            }
            val rows = data.optJSONArray("signals") ?: JSONArray()
            val time = data.optString("time_cn") + " · 北京时间"
            if (data.optBoolean("stale")) {
                val refreshing = data.optBoolean("refreshing")
                status.text = "观察信号数据已过期 · $time"
                box.addView(label(if (refreshing)
                    "后台正在重新扫描；旧信号已停用，不作为买点。"
                    else "旧信号已停用，本轮刷新未获得新数据，请稍后再试。", 12f))
                if (refreshing && followUps < 2) {
                    val generation = pageGeneration
                    val task = Runnable {
                        signalFollowUpTask = null
                        if (isForeground && currentTab == 0 && generation == pageGeneration)
                            loadSignals(status, box, followUps = followUps + 1)
                    }
                    signalFollowUpTask = task
                    signalRefreshHandler.postDelayed(task, 6000L)
                }
                return@fetch
            }
            if (rows.length() == 0) {
                status.text = "当前暂无符合条件的观察信号"
                box.addView(label("模型已接通 · 扫描 ${data.optInt("scanned")} 只候选 · $time", 12f))
                box.addView(label("没有信号时保持观察；当前模型尚未回测，不把“无信号”当故障。", 12f))
                return@fetch
            }
            status.text = "发现 ${rows.length()} 个观察信号 · $time"
            for (i in 0 until rows.length()) {
                val x = rows.getJSONObject(i)
                val code = x.optString("code").takeLast(6)
                val reasons = x.optJSONArray("reasons")
                val reasonText = if (reasons != null) {
                    (0 until reasons.length()).joinToString(" · ") { reasons.optString(it) }
                } else ""
                val text = buildString {
                    append("${x.optString("state")}  ${x.optString("name")}  $code\n")
                    append("${x.optString("type")} · 强度 ${x.optInt("score")}/100")
                    append(" · ${x.optString("pct")}%\n")
                    append("现价 ¥${x.optString("price")}  ·  确认 ¥${x.optString("confirm_price")}  ·  失效 ¥${x.optString("invalid_price")}")
                    if (reasonText.isNotBlank()) append("\n$reasonText")
                }
                box.addView(label(text, 14f).apply {
                    setTextColor(ink)
                    setPadding(0, dp(12), 0, dp(12))
                    setOnClickListener { openStock(code) }
                })
            }
            box.addView(label("试运行信号：先接通并记录，完成样本积累后再做回测与阈值校准。", 12f))
        }
    }

    private fun renderCandidates(box: LinearLayout, rows: JSONArray, updatedAt: String? = null) {
        box.removeAllViews()
        if (!updatedAt.isNullOrBlank()) box.addView(label("读取时间 $updatedAt · 北京时间", 11f))
        if (rows.length() == 0) box.addView(label("当前没有可用候选", 13f))
        for (i in 0 until minOf(20, rows.length())) {
            val x = rows.getJSONObject(i); val code = x.optString("code").takeLast(6)
            val item = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL; setPadding(0, dp(8), 0, dp(10))
                setOnClickListener { openStock(code) }
            }
            val pct = x.optDouble("pct")
            textRow(item, "${x.optString("name")}  $code", pctText(pct), pct)
            item.addView(label("¥${numText(x.optDouble("price"))}  ·  量比 ${numText(x.optDouble("volume_ratio"))}  ·  换手 ${numText(x.optDouble("turnover"))}%", 12f))
            box.addView(item)
        }
    }
    private fun loadLiveCandidates(box: LinearLayout) {
        fetch("/api/candidates?limit=20") { data, _ ->
            if (data == null || !data.optBoolean("ok")) {
                homeMarketStatus?.text = "候选刷新失败，仍显示上次结果；请稍后重试。"
                return@fetch
            }
            renderCandidates(box, if (data.optBoolean("stale")) JSONArray() else data.optJSONArray("candidates") ?: JSONArray(), data.optString("time_cn"))
            if (data.optBoolean("stale")) box.addView(label("候选行情已过期，暂停展示旧候选。", 12f))
            if (data.optString("status") == "fallback_market_cache")
                box.addView(label("备用缓存 · ${data.optInt("cache_age_sec")} 秒前，请核对数据时间。", 11f))
        }
    }
    private fun loadMarket(status: TextView, box: LinearLayout) {
        if (box.childCount == 0) status.text = "正在读取市场行情…"
        fetch("/api/market") { data, error ->
            if (data == null || !data.optBoolean("ok")) {
                status.text = "市场行情暂不可用，请刷新重试。" + (error?.let { "\n$it" } ?: ""); return@fetch
            }
            val complete = data.optBoolean("breadth_complete")
            val advance = data.optInt("advance")
            val decline = data.optInt("decline")
            val flat = data.optInt("flat")
            val mood = MarketRefreshPolicy.breadthMood(advance, decline, flat)
            status.text = "${if (complete) "全覆盖" else "覆盖口径"}情绪 ${mood.label}" +
                (mood.advancePct?.let { " · 上涨占比 ${numText(it, 1)}%" } ?: "") + "\n" +
                "上涨 $advance  ·  下跌 $decline  ·  平盘 $flat\n" +
                "${if (complete) "覆盖" else "部分覆盖"} ${data.optInt("count")} 只  ·  " +
                "${data.optString("amount_scope", "覆盖成交额")} ${numText(data.optDouble("amount_yi"))} 亿\n" +
                "读取时间 ${data.optString("time_cn")} · 北京时间" +
                if (data.optBoolean("stale")) "\n缓存已过期，请核对行情时间。" else ""
            renderCandidates(box, data.optJSONArray("candidates") ?: JSONArray(), data.optString("time_cn"))
        }
    }
    private fun sectionMenu(items: List<Pair<String, String>>, selected: String, onSelect: (String) -> Unit) {
        val buttons = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        items.forEach { (key, title) ->
            buttons.addView(action(title) { onSelect(key) }.apply {
                minWidth = 0; minimumWidth = 0; textSize = 13f; minHeight = dp(48)
                setPadding(dp(3), dp(6), dp(3), dp(6))
                isSelected = key == selected
                setTextColor(if (isSelected) Color.WHITE else ink)
                backgroundTintList = android.content.res.ColorStateList.valueOf(if (isSelected) red else panelColor)
                contentDescription = title + if (isSelected) "，已选中" else ""
            }, LinearLayout.LayoutParams(0, -2, 1f).apply { marginEnd = dp(3) })
        }
        root.addView(buttons, LinearLayout.LayoutParams(-1, -2).apply { bottomMargin = dp(12) })
    }
    private fun research() {
        sectionMenu(listOf("daily" to "每日成果", "archive" to "历史报告", "weekly" to "每周总结", "capital" to "资金观察"), researchSection) {
            researchSection = it; researchCode = ""; researchStockName = ""; researchTask = ""; researchTaskTitle = ""; showTab(2)
        }
        when (researchSection) {
            "archive" -> researchArchiveCard()
            "weekly" -> { researchTask = "weekly_review"; researchTaskTitle = "每周研究总结"; researchArchiveCard() }
            "capital" -> capitalBehaviorCard()
            else -> {
                intradayAutoCard()
                dailyResultsCard()
                recommendationCard()
            }
        }
    }
    private fun validation() {
        sectionMenu(listOf("performance" to "收益统计", "learning" to "学习记录",
            "backtest" to "历史验证", "tasks" to "任务状态"), validationSection) {
            validationSection = it; showTab(3)
        }
        when (validationSection) {
            "learning" -> learningCard()
            "backtest" -> backtestCard()
            "tasks" -> { taskCenterCard(); operationsHealthCard() }
            else -> strategyLabCard()
        }
    }
    private fun researchArchiveCard() {
        val names = linkedMapOf("" to "全部", "market_review" to "每日复盘", "volume_price" to "量价研究",
            "dragon_tiger" to "龙虎榜", "low_position" to "低位启动", "capital_behavior" to "主力行为", "limitup_single" to "每日打板", "early_pair" to "早盘9:50荐股", "late_pair" to "下午2:40荐股")
        if (researchCode.isNotBlank()) {
            card("${researchStockName} $researchCode · 关联研究").apply {
                addView(label("以下全文包含这只股票的研究来源。", 12f))
                addView(action("查看全部股票研究") { researchCode = ""; researchStockName = ""; openResearchArchive() })
            }
        }
        if (researchTask.isNotBlank()) {
            val selection = card("当前任务：$researchTaskTitle")
            selection.addView(action("查看全部研究") { researchTask = ""; researchTaskTitle = ""; openResearchArchive() })
        }
        val archive = card("研究历史")
        val day = EditText(this).apply { hint = "按日期查看：2026-09-30"; textSize = 14f; isSingleLine = true }
        archive.addView(day)
        val chips = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        archive.addView(HorizontalScrollView(this).apply { isHorizontalScrollBarEnabled = false; addView(chips) })
        var track = ""; var offset = 0; var requestId = 0
        val status = label("正在读取历史…", 12f); archive.addView(status)
        val items = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }; archive.addView(items)
        val more = action("加载更早记录") { }; more.visibility = View.GONE
        fun load(append: Boolean = false) {
            val filterDate = day.text.toString().trim()
            if (filterDate.isNotBlank() && !Regex("[0-9]{4}-[0-9]{2}-[0-9]{2}").matches(filterDate)) {
                day.error = "日期格式为 YYYY-MM-DD"; return
            }
            if (!append) { offset = 0; items.removeAllViews(); more.visibility = View.GONE }
            val id = ++requestId
            status.text = "正在读取历史…"; more.isEnabled = false
            val path = "/api/research?limit=20&offset=$offset&track=$track&date=$filterDate&task=$researchTask&code=$researchCode"
            fetch(path) { data, error ->
                if (id != requestId) return@fetch
                more.isEnabled = true
                if (data == null || !data.optBoolean("ok")) {
                    status.text = "研究档案暂不可用。" + (error?.let { "\n$it" } ?: ""); return@fetch
                }
                val rows = data.optJSONArray("items") ?: JSONArray()
                status.text = (if (data.optBoolean("_offline")) "离线缓存 · " else "") +
                    "共 ${data.optInt("total", rows.length())} 篇 · 点击展开全文"
                if (rows.length() == 0 && !append) items.addView(label("该日期或栏目暂无已归档记录。", 13f))
                for (i in 0 until rows.length()) {
                    val x = rows.getJSONObject(i)
                    if (x.optString("track") == "quant_research") continue
                    val wrapper = LinearLayout(this).apply {
                        orientation = LinearLayout.VERTICAL; setPadding(0, dp(12), 0, dp(16))
                    }
                    wrapper.addView(label("${x.optString("date")} · ${names[x.optString("track")] ?: x.optString("track")}", 12f))
                    wrapper.addView(label(x.optString("title"), 17f, true))
                    wrapper.addView(label(x.optString("summary"), 14f).apply { setTextColor(ink) })
                    val body = label(x.optString("body", x.optString("summary")), 14f).apply {
                        setTextColor(ink); setTextIsSelectable(true); visibility = View.GONE
                    }
                    wrapper.addView(body)
                    val toggle = action("展开全文") { }
                    toggle.setOnClickListener {
                        body.visibility = if (body.visibility == View.VISIBLE) View.GONE else View.VISIBLE
                        toggle.text = if (body.visibility == View.VISIBLE) "收起全文" else "展开全文"
                    }
                    wrapper.addView(toggle)
                    items.addView(wrapper)
                }
                offset += rows.length()
                more.visibility = if (data.optBoolean("has_more")) View.VISIBLE else View.GONE
            }
        }
        names.forEach { (key, title) ->
            chips.addView(action(title) { researchTask = ""; researchTaskTitle = ""; track = key; load() })
        }
        archive.addView(action("按日期筛选 / 刷新") { load() })
        more.setOnClickListener { load(true) }; archive.addView(more); load()
    }
    private fun strategyLabCard() {
        val panel = card("成功率与收益")
        panel.addView(label("上涨比例与平均收益分别排序；按周期和策略版本查看。", 12f))
        val source = Spinner(this)
        val sourceNames = listOf("盘后研究", "早盘 09:50", "尾盘 14:40", "低位形态")
        source.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, sourceNames)
        panel.addView(source)
        val periods = listOf(1, 2, 5, 10)
        val holding = Spinner(this)
        holding.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, periods.map { "T+$it" })
        panel.addView(holding)
        val controls = LinearLayout(this)
        var metric = "by_positive_rate"
        val status = label("正在读取分组统计…", 12f)
        val rows = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        var loaded: JSONObject? = null
        var requestId = 0
        fun value(row: JSONObject, key: String): String =
            if (row.isNull(key) || !row.has(key)) "—"
            else if (key == "positive_price_rate_pct") numText(row.optDouble(key), 1) + "%"
            else pctText(row.optDouble(key))
        val strategyNames = mapOf("market_review_conditional" to "复盘条件观察",
            "combined_limitup_watch" to "综合观察", "limitup_single_v1" to "打板观察 v1",
            "low_position_shape_proxy_v1" to "低位结构", "low_chase" to "低追高观察",
            "momentum_control" to "涨幅对照", "late_pair" to "尾盘观察", "early_pair" to "早盘观察")
        fun render() {
            rows.removeAllViews()
            val data = loaded ?: return
            val dual = data.optJSONObject("dual_objective_research")
            if (dual == null) {
                status.text = "分组统计尚未就绪，请稍后刷新。"
                return
            }
            val selected = source.selectedItemPosition
            val family = when (selected) { 1, 2 -> "intraday_quote_proxy"; 3 -> "low_position_structure"; else -> "recommendation_close_proxy" }
            val slot = when (selected) { 1 -> "early_pair"; 2 -> "late_pair"; else -> "close_research" }
            val horizon = periods[holding.selectedItemPosition.coerceIn(0, periods.lastIndex)]
            val groups = dual.optJSONArray("groups") ?: JSONArray()
            val rankings = dual.optJSONArray("rankings") ?: JSONArray()
            val matching = (0 until rankings.length()).mapNotNull { rankings.optJSONObject(it) }
                .filter { it.optString("family") == family && it.optString("slot") == slot && it.optInt("horizon") == horizon }
            status.text = sourceNames[selected] + " · T+$horizon · " +
                if (metric == "by_positive_rate") "按上涨比例排序" else "按平均收益排序"
            if (matching.isEmpty()) rows.addView(label("当前分组尚无成熟样本，继续跟踪。", 13f))
            for (comparison in matching) {
                val ids = comparison.optJSONArray(metric) ?: JSONArray()
                for (i in 0 until ids.length()) {
                    val row = (0 until groups.length()).mapNotNull { groups.optJSONObject(it) }
                        .firstOrNull { it.optString("id") == ids.optString(i) } ?: continue
                    val name = strategyNames[row.optString("strategy")] ?: row.optString("strategy")
                    rows.addView(label("${i + 1}. $name", 16f, true))
                    rows.addView(label("上涨比例 ${value(row, "positive_price_rate_pct")} · 平均 ${value(row, "mean_price_change_pct")}", 13f).apply { setTextColor(ink) })
                    rows.addView(label("${row.optInt("sample_count")} 个事件 · ${row.optInt("distinct_anchor_dates")} 个基准日期 · 中位 ${value(row, "median_price_change_pct")}", 12f))
                    val detail = label("平均上涨 ${value(row, "average_positive_change_pct")} · 平均下跌 ${value(row, "average_negative_change_pct")}\n" +
                        "盈亏幅度比 " + (if (row.isNull("payoff_ratio")) "—" else row.optString("payoff_ratio")) +
                        " · 最差收盘变化 ${value(row, "worst_close_change_pct")}\n" +
                        "路径最差不利波动 ${value(row, "worst_path_mae_pct")}\n" +
                        "版本：${row.optString("version")} · 缺失或未成熟 ${row.optInt("expected_event_count") - row.optInt("sample_count")} 个", 12f).apply { visibility = View.GONE }
                    val toggle = action("查看盈亏与风险") { }
                    toggle.setOnClickListener {
                        detail.visibility = if (detail.visibility == View.VISIBLE) View.GONE else View.VISIBLE
                        toggle.text = if (detail.visibility == View.VISIBLE) "收起明细" else "查看盈亏与风险"
                    }
                    rows.addView(toggle); rows.addView(detail)
                }
            }
            rows.addView(label("当前为价格观察，成交净收益尚未验证。小样本排序不代表稳定优势。", 12f))
        }
        fun load() {
            val id = ++requestId
            loaded = null; rows.removeAllViews(); status.text = "正在读取分组统计…"
            val path = when (source.selectedItemPosition) {
                1 -> "/api/intraday-performance?slot=early_pair"
                2 -> "/api/intraday-performance?slot=late_pair"
                else -> "/api/strategy-lab"
            }
            fetch(path) { data, error ->
                if (id != requestId) return@fetch
                if (data == null || !data.optBoolean("ok")) {
                    status.text = "统计暂不可用，请刷新重试。" + (error?.let { "\n$it" } ?: "")
                } else { loaded = data; render() }
            }
        }
        controls.addView(action("看上涨比例") { metric = "by_positive_rate"; render() }, LinearLayout.LayoutParams(0, -2, 1f))
        controls.addView(action("看平均收益") { metric = "by_mean_return"; render() }, LinearLayout.LayoutParams(0, -2, 1f))
        panel.addView(controls); panel.addView(status); panel.addView(rows)
        panel.addView(action("刷新统计") { load() })
        source.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) { load() }
            override fun onNothingSelected(parent: AdapterView<*>?) { }
        }
        holding.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) { render() }
            override fun onNothingSelected(parent: AdapterView<*>?) { }
        }
    }

    private fun operationsHealthCard() {
        val panel = card("系统健康 · 任务与行情")
        panel.addView(label("按北京时间区分完整研究、Railway常驻盘中观察与行情提供方；异常不会伪装成研究完成。", 12f))
        val delivery = label("正在核验完整研究交付…", 12f)
        val intraday = label("正在核验9:50 / 14:40驻留记录…", 12f)
        val providers = label("正在核验行情源记录…", 12f)
        panel.addView(delivery); panel.addView(intraday); panel.addView(providers)
        fun load() {
            fetch("/api/operations/delivery") { data, _ ->
                if (data == null || !data.optBoolean("ok")) {
                    delivery.text = "完整研究交付：证据不可用"
                    intraday.text = "盘中观察：请核验Railway存储状态"
                    return@fetch
                }
                val total = data.optInt("checked_task_count")
                delivery.text = "研究交易日 " + data.optString("date_cn") +
                    " · 完整核验 " + data.optInt("verified_count") + "/$total" +
                    " · 状态 " + data.optString("status")
                val resident = data.optJSONObject("resident_intraday")
                val rows = resident?.optJSONArray("items") ?: JSONArray()
                val parts = mutableListOf<String>()
                for (i in 0 until rows.length()) {
                    val row = rows.optJSONObject(i) ?: continue
                    val slot = if (row.optString("task_id") == "early_pair") "9:50" else "14:40"
                    parts.add(slot + " " + row.optString("status"))
                }
                intraday.text = "盘中驻留：" + (if (parts.isEmpty()) "状态未知" else parts.joinToString(" · "))
            }
            fetch("/api/operations/providers") { data, _ ->
                if (data == null || !data.optBoolean("ok")) {
                    providers.text = "行情源监测：暂无可信诊断"
                    return@fetch
                }
                val stats = data.optJSONObject("by_kind")
                val lines = listOf("quote_batch" to "报价", "minute" to "分钟",
                                   "daily" to "日线").map { (key, name) ->
                    val row = stats?.optJSONObject(key)
                    name + " " + (row?.optString("latest_status") ?: "暂无记录")
                }
                providers.text = "提供方诊断（进程内记录，不跨重启）： " + lines.joinToString(" · ")
            }
        }
        panel.addView(action("刷新系统健康") { load() })
        load()
    }

    private fun learningCard() {
        val panel = card("每日学习验证 · T+1 / T+2 / T+5 / T+10")
        panel.addView(label("把历史荐股与低位启动形态观察分开追踪：T+1/T+2/T+5/T+10的参考价变化只代表日线代理表现，不是成交收益，也不自动调整交易规则。", 12f))
        val status = label("正在检查学习记录…", 12f)
        val history = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        panel.addView(status)
        panel.addView(history)
        fun render() {
            fetch("/api/learning?limit=7") { data, error ->
                history.removeAllViews()
                if (data == null || !data.optBoolean("ok")) {
                    status.text = "学习归档暂不可用。" + (error?.let { "\n" + it } ?: "")
                    return@fetch
                }
                val latest = data.optJSONObject("latest")
                if (latest == null) {
                    status.text = "学习流程已配置 · 尚无收盘后的实际执行记录"
                    history.addView(label("每日研究结果必须经过行情核验后才能加入训练样本；不会自动把未验证规则投入实盘。", 12f))
                    return@fetch
                }
                status.text = "最近核验 " + latest.optString("date") + " · 累积执行 " +
                    data.optInt("snapshot_count") + " 次 · 信号 " + latest.optInt("sample_count") + " 条"
                val validation = latest.optJSONObject("validation")
                history.addView(label("验证阶段：" + (validation?.optString("status") ?: "待核验") +
                    " · 样本外统计：" + (validation?.optInt("total_mature_t2_featured") ?: 0) + " 条", 13f, true))
                history.addView(label("模型权重没有自动改动；只有足够数量的独立样本通过样本外检验，才可能形成待审核的新规则。", 12f))
                val counts = latest.optJSONObject("status_counts")
                if (counts != null) {
                    history.addView(label("状态：已观察 " + counts.optInt("observed") +
                        " · 等待到期 " + counts.optInt("pending") +
                        " · 其他或待核验 " +
                        (latest.optInt("sample_count") - counts.optInt("observed") - counts.optInt("pending")).coerceAtLeast(0), 12f))
                }
                val low = latest.optJSONObject("low_position_summary")
                if (low != null) {
                    history.addView(label("低位启动 · 独立前瞻样本（非荐股）", 13f, true))
                    history.addView(label("已冻结观察 " + low.optInt("sample_count") + " 只次；独立信号日期 " +
                        low.optInt("unique_signal_dates") + " 天。观察池有限，不是全A抽样，也尚未经过样本外胜率验证。", 12f))
                    val horizons = low.optJSONObject("horizons")
                    for (h in listOf(1, 2, 5, 10, 30)) {
                        val stats = horizons?.optJSONObject(h.toString()) ?: continue
                        val n = stats.optInt("matured_count")
                        if (n > 0) {
                            history.addView(label("T+" + h + " · 到期样本 " + n +
                                " · 平均收盘涨跌 " + pctText(stats.optDouble("mean_close_pct")) +
                                " · 正收益占比 " + stats.optString("positive_close_rate_pct") +
                                "% · 中位不利波动 " + pctText(stats.optDouble("median_intraperiod_mae_pct")), 12f))
                        } else {
                            history.addView(label("T+" + h + " · 暂无有效成熟样本", 12f))
                        }
                    }
                    val shapeRows = latest.optJSONArray("low_position_evaluations") ?: JSONArray()
                    for (i in 0 until minOf(5, shapeRows.length())) {
                        val sample = shapeRows.optJSONObject(i) ?: continue
                        val hz = sample.optJSONArray("horizons") ?: JSONArray()
                        val t2 = (0 until hz.length()).mapNotNull { hz.optJSONObject(it) }
                            .firstOrNull { it.optInt("h") == 2 && it.optString("status") == "observed" }
                        if (t2 != null) {
                            history.addView(label("样本 " + sample.optString("code") +
                                " · T+2 " + pctText(t2.optDouble("close_pct")) +
                                " · MAE " + pctText(t2.optDouble("mae_pct")), 12f))
                        }
                    }
                    history.addView(label("指标是信号日收盘到后续交易日收盘的价格代理；没有验证次日可买入、滑点、手续费或涨停排队，因此不能当作策略实际收益。", 12f))
                }
                val rows = latest.optJSONArray("evaluations") ?: JSONArray()
                val mature = (0 until rows.length()).mapNotNull { rows.optJSONObject(it) }
                    .filter { it.optString("status") == "observed" }.take(8)
                if (mature.isNotEmpty()) history.addView(label("最近快照中的已成熟T+2价格观察", 13f, true))
                for (item in mature) {
                    val points = item.optJSONArray("horizons") ?: continue
                    val t2 = (0 until points.length()).mapNotNull { points.optJSONObject(it) }
                        .firstOrNull { it.optInt("h") == 2 && it.optString("status") == "observed" }
                    if (t2 != null) history.addView(label(
                        item.optString("code") + " · " + item.optString("strategy") +
                        " · T+2参考收盘 " + pctText(t2.optDouble("close_pct")) +
                        " · 区间MAE " + pctText(t2.optDouble("mae_pct")), 12f))
                }
                val proposals = validation?.optJSONArray("rule_proposals") ?: JSONArray()
                for (i in 0 until proposals.length()) {
                    val item = proposals.optJSONObject(i) ?: continue
                    history.addView(label("影子规则 " + item.optString("rule") +
                        " ≥ " + item.optInt("threshold") +
                        " · 样本外提升 " + item.optString("holdout_uplift_pct_points") +
                        "个百分点（未自动启用）", 12f))
                }
            }
        }
        panel.addView(action("刷新每日学习记录") { render() })
        render()
    }

    private fun dailyResultsCard() {
        val panel = card("每日定时研究成果")
        val status = label("正在读取最近交易日成果…", 12f)
        val rows = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        panel.addView(status)
        panel.addView(rows)
        val refresh = action("刷新每日成果") { }
        var displayedDate: String? = null
        // Reattach only a panel belonging to the same immutable report on the
        // same date. The panel retains both its contents and any in-flight click.
        val reportPanels = mutableMapOf<String, LinearLayout>()
        fun reportPanel(reportId: String, path: String): LinearLayout {
            val wrapper = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
            val details = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
            val toggle = action("阅读全文") { }
            var loaded = false
            toggle.setOnClickListener {
                if (loaded) {
                    details.visibility = if (details.visibility == View.VISIBLE) View.GONE else View.VISIBLE
                    toggle.text = if (details.visibility == View.VISIBLE) "收起全文" else "阅读全文"
                } else {
                    toggle.isEnabled = false
                    fetch(path, accept = { data ->
                        val report = data.optJSONObject("report")
                        DailyResearchPresentation.validReport(data.optBoolean("ok"), reportId,
                            report?.optString("id").orEmpty(), report?.optString("body").orEmpty())
                    }) { result, _ ->
                        toggle.isEnabled = true
                        val report = result?.optJSONObject("report")
                        details.removeAllViews()
                        if (report == null) {
                            details.addView(label("报告暂时无法读取，点击重试。", 12f))
                        } else {
                            loaded = true
                            if (result?.optBoolean("_offline") == true) details.addView(label("在线读取失败 · 离线报告正文", 11f))
                            details.addView(label(report.optString("title"), 16f, true))
                            details.addView(label("发布于 " + report.optString("published_at"), 11f))
                            details.addView(label(report.optString("body").replace("\\n", "\n"), 14f).apply {
                                setTextColor(ink); setTextIsSelectable(true)
                            })
                            toggle.text = "收起全文"
                        }
                    }
                }
            }
            wrapper.addView(toggle)
            wrapper.addView(details)
            return wrapper
        }
        fun load() {
            refresh.isEnabled = false
            status.text = displayedDate?.let { "正在刷新… 暂保留 $it 成果。" } ?: "正在读取最近交易日成果…"
            fetch("/api/daily-results?limit=7", accept = {
                DailyResearchPresentation.validList(it.optBoolean("ok"), it.optString("date_cn"), it.optJSONArray("items") != null)
            }) { data, error ->
                refresh.isEnabled = true
                if (data == null || !data.optBoolean("ok")) {
                    status.text = (displayedDate?.let { "在线刷新失败，保留 $it 的上次成果。请重试。" }
                        ?: "每日成果暂不可用，请刷新重试。") + (error?.let { "\n$it" } ?: "")
                    return@fetch
                }
                val date = data.optString("date_cn")
                val offline = data.optBoolean("_offline")
                if (DailyResearchPresentation.keepDisplayedList(displayedDate, date, offline)) {
                    status.text = "在线刷新失败 · 保留 $displayedDate 已显示的成果。请重试。"
                    return@fetch
                }
                status.text = (if (offline) "在线刷新失败 · 离线缓存\n" else "") +
                    date + " · 已发布 " + data.optInt("published_count") +
                    "/" + data.optInt("total") + " 项 · 完整完成 " + data.optInt("completed_count") + " 项\n" +
                    "沪深股票研究；部分成果和待补做项目分别保留。"
                if (date != displayedDate) reportPanels.clear()
                displayedDate = date
                rows.removeAllViews()
                val visibleReportIds = mutableSetOf<String>()
                val items = data.optJSONArray("items") ?: JSONArray()
                for (i in 0 until items.length()) {
                    val row = items.optJSONObject(i) ?: continue
                    rows.addView(label(row.optString("title") + " · " +
                        DailyResearchPresentation.state(row.optString("status"), row.optBoolean("published"),
                            row.optBoolean("full_research_completed")), 15f, true))
                    val publishedAt = row.optString("published_at_cn").ifBlank {
                        ResearchCandidatePresentation.beijingTime(row.optString("published_at")).orEmpty()
                    }
                    if (publishedAt.isNotBlank()) {
                        rows.addView(label("发布时间：北京时间 " + publishedAt.replace("T", " ") + "（UTC+8）", 11f))
                    }
                    rows.addView(label(row.optString("summary"), 12f).apply { maxLines = 2; ellipsize = android.text.TextUtils.TruncateAt.END })
                    val shadows = row.optJSONArray("research_shadow_candidates") ?: JSONArray()
                    for (j in 0 until shadows.length()) {
                        val candidate = shadows.optJSONObject(j) ?: continue
                        val code = candidate.optString("code")
                        val candidateCard = LinearLayout(this).apply {
                            orientation = LinearLayout.VERTICAL
                            setPadding(dp(14), dp(10), dp(14), dp(10))
                            background = surface(if (isNight) Color.rgb(45, 40, 47) else Color.rgb(255, 247, 248), 12)
                            contentDescription = candidate.optString("name") + code + "研究观察详情"
                        }
                        rows.addView(candidateCard, LinearLayout.LayoutParams(-1, -2).apply {
                            topMargin = dp(6); bottomMargin = dp(6)
                        })
                        candidateCard.addView(label(candidate.optString("name") + "（" + code + "）", 20f, true).apply {
                            setOnClickListener { openStock(code) }
                        })
                        val qualification = ResearchCandidatePresentation.qualification(
                            row.optString("task_id"), candidate.optString("candidate_status"),
                            candidate.optBoolean("formal_buy_signal"), row.optBoolean("full_research_completed"),
                            candidate.optString("display_qualification"))
                        candidateCard.addView(label("资格：$qualification", 14f, true).apply {
                            setTextColor(if (qualification == "最终研究双标") red else ink)
                        })
                        val referenceAt = candidate.optString("reference_as_of_cn").ifBlank {
                            ResearchCandidatePresentation.beijingTime(candidate.optString("reference_as_of")).orEmpty()
                        }
                        val price = if (candidate.isNull("reference_price")) "" else candidate.optString("reference_price")
                        candidateCard.addView(label("参考价：" + (price.ifBlank { "未归档" }) +
                            if (referenceAt.isNotBlank()) "｜北京时间 " + referenceAt.replace("T", " ") + "（UTC+8）" else "｜参考时点未归档", 12f))
                        val trigger = candidate.optString("trigger_condition")
                        candidateCard.addView(label("触发：" + trigger.ifBlank {
                            "未结构化归档；请打开原报告核对，不能据此直接交易"
                        }, 12f).apply { setTextColor(ink) })
                        val abandon = candidate.optString("abandon_condition").ifBlank { candidate.optString("risk") }
                        candidateCard.addView(label("放弃/风险：" + abandon.ifBlank {
                            "未结构化归档；证据不足时放弃"
                        }, 12f).apply { setTextColor(ink) })
                        val hypothesis = candidate.optString("hypothesis")
                        if (hypothesis.isNotBlank()) candidateCard.addView(label("研究依据：$hypothesis", 12f))
                        val planned = candidate.optString("planned_observation_date")
                        val exit = candidate.optString("earliest_legal_exit_if_entered")
                        if (planned.isNotBlank() || exit.isNotBlank()) candidateCard.addView(label(
                            "计划观察日：" + planned.ifBlank { "未归档" } +
                                "｜若实际入场，最早合法退出：" + exit.ifBlank { "待核验" }, 11f))
                        candidateCard.addView(action("查看个股详情") { openStock(code) })
                    }
                    if (row.optBoolean("published")) {
                        val reportId = row.optString("report_id")
                        val path = DailyResearchPresentation.reportPath(reportId, row.optString("detail_path"))
                        if (path == null) {
                            rows.addView(label("报告链接暂不可核对，可到历史报告查询。", 12f))
                        } else if (visibleReportIds.add(reportId)) {
                            rows.addView(reportPanels.getOrPut(reportId) { reportPanel(reportId, path) })
                        }
                    }
                }
                reportPanels.keys.retainAll(visibleReportIds)
            }
        }
        refresh.setOnClickListener { load() }
        panel.addView(refresh)
        load()
    }

    private fun intradayAutoCard() {
        val panel = card("14:40 / 09:50 · 自动盘中研究")
        panel.addView(label("按北京时间保留原时点观察候选；点击股票查看详情。", 12f))
        val output = label("正在读取盘中自动执行记录…", 12f)
        val rows = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        panel.addView(output)
        panel.addView(rows)
        val slots = listOf("early_pair" to "09:50", "late_pair" to "14:40")
        val refresh: () -> Unit = {
            output.text = "正在读取服务器执行记录…"
            rows.removeAllViews()
            for ((slot, title) in slots) {
                val slotRows = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
                rows.addView(slotRows)
                fetch("/api/intraday-live?slot=" + slot) { data, error ->
                    if (data == null || !data.optBoolean("ok")) {
                        slotRows.addView(label(title + " 数据暂不可用" +
                            (error?.let { "：" + it } ?: ""), 12f))
                        return@fetch
                    }
                    val current = data.optString("current_status")
                    val item = data.optJSONObject("latest")
                    val state = when(current) {
                        "observed" -> "已发布观察候选"
                        "no_signal" -> "当时没有符合条件的候选"
                        "blocked" -> "行情或历史证据不足"
                        "scheduled" -> "等待指定时间"
                        "missed" -> "本日未成功执行"
                        "closed" -> "非交易时段"
                        else -> "尚无执行记录"
                    }
                    val date = item?.optString("date") ?: ""
                    val matchesToday = data.optString("time_cn").take(10) == date
                    slotRows.addView(label(title + " · " + state +
                        if (date.isNotBlank()) "（" + date + (if (matchesToday) "，当日" else "，历史") + "）" else "", 14f, true))
                    if (item != null) {
                        slotRows.addView(label("检查 " + item.optInt("scanned") + " 只；时效合格报价 " +
                            item.optInt("fresh_quotes") + " 只；日线检查 " +
                            item.optInt("daily_checked") + " 只。", 12f))
                        val candidates = item.optJSONArray("candidates") ?: JSONArray()
                        if (candidates.length() == 0) {
                            slotRows.addView(label("本次候选尚未交付，需检查行情并补做；历史空记录保留。", 12f))
                        }
                        for (i in 0 until candidates.length()) {
                            val c = candidates.optJSONObject(i) ?: continue
                            slotRows.addView(label(c.optString("name") + "（" + c.optString("code") +
                                "） · " + c.optString("pct") + "%", 14f, true).apply {
                                setOnClickListener { openStock(c.optString("code")) }
                            })
                            slotRows.addView(label("参考价 " + c.optString("price") + " · " + c.optString("as_of"), 11f))
                            val detail = label("证据：" + (if (c.optString("evidence_tier") == "timestamped_quote_only")
                                "仅时点报价，历史核验未完成" else "报价与历史结构观察") +
                                "\n风险：" + c.optString("risk"), 12f).apply { visibility = View.GONE }
                            val toggle = action("查看观察依据") { }
                            toggle.setOnClickListener {
                                detail.visibility = if (detail.visibility == View.VISIBLE) View.GONE else View.VISIBLE
                                toggle.text = if (detail.visibility == View.VISIBLE) "收起依据" else "查看观察依据"
                            }
                            slotRows.addView(toggle); slotRows.addView(detail)
                        }
                    }
                }
            }
            output.text = "最新记录以北京时间显示；失败与空名单均保留。"
        }
        panel.addView(action("刷新14:40 / 09:50执行结果") { refresh() })
        refresh()
    }

    private fun capitalBehaviorCard() {
        val panel = card("主力行为识别 · 研究测试")
        panel.addView(label("按已完成日线分析吸筹、整理尾声、突破和派发的代理信号；不是主力账户数据，也不代表已经验证胜率。", 12f))
        val codeField = EditText(this).apply {
            hint = "输入6位股票代码，例如 002472"
            textSize = 15f
            isSingleLine = true
            inputType = android.text.InputType.TYPE_CLASS_NUMBER
            if (selectedCode.matches(Regex("[0-9]{6}"))) setText(selectedCode)
        }
        val autoSummary = label("正在读取每日疑似吸筹观察名单（北京时间18:10后更新）...", 12f)
        val autoItems = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        panel.addView(label("每日疑似吸筹观察名单 · 自动筛选（非交易推荐）", 15f, true))
        panel.addView(label("仅统计研究池及部分活跃股；量价代理无法确认实际主力建仓，评分未验证胜率。最多5只，无符合条件则空名单。", 12f))
        panel.addView(autoSummary)
        panel.addView(autoItems)
        val refreshCapitalWatch: () -> Unit = {
            autoSummary.text = "正在读取已发布的研究名单..."
            autoItems.removeAllViews()
            fetch("/api/capital-watch") { data, error ->
                if (data == null || !data.optBoolean("ok")) {
                    autoSummary.text = "每日名单暂不可用，请稍后刷新。" +
                        (error?.let { " " + it } ?: "")
                } else {
                    val latest = data.optJSONObject("latest")
                    if (latest == null) {
                        autoSummary.text = "自动扫描任务已配置，尚无成功发布的每日研究记录。"
                    } else {
                        val date = latest.optString("date")
                        val state = latest.optString("status")
                        val scanned = latest.optInt("scanned")
                        val valid = latest.optInt("valid_daily")
                        val published = latest.optString("published_at")
                        val freshness = if (data.optString("status") == "latest_trade_day") "当日" else "上一研究日"
                        autoSummary.text = freshness + " " + date +
                            " · 请求分析 " + scanned + " 只 · 同日有效 " + valid +
                            " 只 · 发布 " + published.substringAfter("T").take(5) + " 北京时间"
                        val picks = latest.optJSONArray("candidates") ?: JSONArray()
                        if (picks.length() == 0) {
                            val note = latest.optString("note")
                            autoItems.addView(label("本次未发布符合要求的候选。" +
                                (if (note.isNotBlank()) "\n" + note else ""), 12f))
                        } else {
                            for (i in 0 until picks.length()) {
                                val row = picks.optJSONObject(i) ?: continue
                                val code = row.optString("code")
                                val name = row.optString("name").takeIf { it.isNotBlank() && it != "null" } ?: "证券"
                                val stage = row.optString("stage_title")
                                autoItems.addView(label((i + 1).toString() + ". " + name +
                                    " " + code + " · " + stage + " · 观察分 " + row.optInt("score"), 14f, true))
                                val reasons = row.optJSONArray("evidence")
                                if (reasons != null) {
                                    for (j in 0 until minOf(3, reasons.length())) {
                                        autoItems.addView(label("依据 · " + reasons.optString(j), 12f))
                                    }
                                }
                                val risks = row.optJSONArray("risk")
                                if (risks != null && risks.length() > 0)
                                    autoItems.addView(label("风险 · " + risks.optString(0), 12f))
                                autoItems.addView(action("填入 " + code + " 并自行核验") {
                                    codeField.setText(code)
                                    codeField.setSelection(code.length)
                                })
                            }
                        }
                        val errors = latest.optJSONObject("provider_errors")
                        if (state == "blocked" || (errors != null && errors.length() > 0)) {
                            autoItems.addView(label("部分行情源不可用，实际覆盖范围有限；具体状态：" + state, 12f))
                        }
                    }
                }
            }
        }
        panel.addView(action("刷新每日自动观察名单") { refreshCapitalWatch() })
        refreshCapitalWatch()
        panel.addView(label("手动输入股票代码 · 随时查询", 15f, true))
        panel.addView(codeField)
        val status = label("选择股票后可按需分析，不占用每日研究任务。", 12f)
        panel.addView(status)
        val details = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        panel.addView(details)
        panel.addView(action("分析吸筹 / 启动 / 派发迹象") {
            val code = codeField.text.toString().trim()
            if (!code.matches(Regex("[0-9]{6}"))) {
                codeField.error = "请输入6位股票代码"
                return@action
            }
            status.text = "正在读取已完成日线..."
            details.removeAllViews()
            fetch("/api/stocks/" + code + "/capital-behavior") { data, error ->
                if (data == null || !data.optBoolean("ok")) {
                    val available = data?.optInt("completed_bars", -1) ?: -1
                    val minimum = data?.optInt("required_bars", 61) ?: 61
                    val note = data?.optString("note") ?: ""
                    val issues = data?.optJSONArray("provider_errors")
                    val providers = (0 until (issues?.length() ?: 0))
                        .map { i -> issues?.optString(i) ?: "" }
                        .filter { it.isNotBlank() }.take(4).joinToString("、")
                    val info = mutableListOf("未能完成 " + code + " 的主力行为分析。")
                    if (available >= 0) info.add("已取得 " + available + " 根已完成日线，至少需要 " + minimum + " 根。")
                    if (note.isNotBlank()) info.add(note)
                    if (providers.isNotBlank()) info.add("数据源异常：" + providers)
                    if (!error.isNullOrBlank()) info.add("网络问题：" + error)
                    info.add("证据不足，不生成猜测结论；可稍后重试。")
                    status.text = info.joinToString("\n")
                    return@fetch
                }
                val sourceName = when (data.optString("source")) {
                    "tencent_qfq_daily" -> "腾讯财经 · 前复权日线"
                    "tencent_unadjusted_daily" -> "腾讯财经 · 不复权日线"
                    "eastmoney_kline" -> "东方财富 · 日线"
                    else -> data.optString("source")
                }
                val sourceProblems = data.optJSONArray("provider_errors")
                val fallbackNote = if (data.optString("source") == "tencent_qfq_daily" &&
                    sourceProblems != null && sourceProblems.length() > 0) " · 已自动切换备用接口" else ""
                status.text = "数据日期 " + data.optString("as_of") +
                    " · 已完成日线 " + data.optInt("daily_bars") +
                    " · 来源 " + sourceName + fallbackNote
                details.addView(label(data.optString("stage_title") +
                    " · 探索性得分 " + data.optInt("exploratory_score") + "/100", 17f, true))
                details.addView(label("得分尚未校准为上涨概率；不能识别具体主力的真实仓位。", 12f))
                val obs = data.optJSONObject("observations")
                if (obs != null) {
                    details.addView(label(
                        "近20日量比 " + obs.optString("relative_volume20") +
                        " · 20日涨跌幅 " + obs.optString("return20_pct") + "%" +
                        " · 近60日价格位置 " + obs.optString("price_location60"), 12f))
                }
                val evidence = data.optJSONArray("evidence") ?: JSONArray()
                for (i in 0 until evidence.length()) details.addView(label("依据 · " + evidence.optString(i), 13f))
                val risks = data.optJSONArray("risks") ?: JSONArray()
                for (i in 0 until risks.length()) details.addView(label("风险 · " + risks.optString(i), 12f))
                details.addView(label("下一步 · " + data.optString("next_step"), 12f))
            }
        })
        val knowledge = label("", 12f)
        panel.addView(action("检查后台研究积累与学习状态") {
            knowledge.text = "正在检查归档..."
            fetch("/api/research-knowledge") { data, _ ->
                if (data == null || !data.optBoolean("ok")) {
                    knowledge.text = "研究档案状态暂不可用。"
                    return@fetch
                }
                val counts = data.optJSONObject("archive_report_counts")
                val total = counts?.let { obj ->
                    val keys = obj.keys()
                    var sum = 0
                    while (keys.hasNext()) sum += obj.optInt(keys.next())
                    sum
                } ?: 0
                knowledge.text = "已有历史报告 " + total + " 篇（按存档统计）" +
                    "\\n研究结论目前没有自动用历史盈亏训练模型；历史样本和验证状态保留，用于后续严谨回测。"
            }
        })
        panel.addView(knowledge)
    }

    private fun taskCenterCard() {
        val parent = card("定时任务中心")
        parent.addView(label("每日研究与App独立研究分开显示；低位启动、龙虎榜、主力行为研究不占用每日自动调度。历史报告不等于本次任务已执行。", 12f))
        val status = label("正在读取任务…", 12f); parent.addView(status)
        val box = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; visibility = View.GONE }
        val toggle = action("展开任务安排") { }
        toggle.setOnClickListener {
            box.visibility = if (box.visibility == View.VISIBLE) View.GONE else View.VISIBLE
            toggle.text = if (box.visibility == View.VISIBLE) "收起任务安排" else "展开任务安排"
        }
        parent.addView(toggle); parent.addView(box)
        val states = mapOf("running" to "执行中", "waiting" to "等待研究齐备",
            "completed" to "已完成", "partial" to "完成部分取证", "blocked" to "遇到阻碍", "failed" to "执行失败",
            "report_missing" to "报告待发布")
        fun renderEvent(event: JSONObject): String {
            val source = when (event.optString("trigger")) {
                "manual" -> "本次人工工作"
                "manual_backfill" -> "事后补录（非准点执行）"
                else -> "定时执行"
            }
            return "$source · ${states[event.optString("status")] ?: "状态待核验"}\n" +
                event.optString("recorded_at") + "\n" + event.optString("summary")
        }
        fun load() {
            fetch("/api/tasks") { data, _ ->
                if (data == null || !data.optBoolean("ok")) {
                    status.text = "任务记录暂不可用，请刷新重试。"; return@fetch
                }
                val rows = data.optJSONArray("items") ?: JSONArray()
                status.text = (if (data.optBoolean("_offline")) "离线缓存 · " else "") +
                    "${rows.length()}项任务 · 最近记录以实际执行回执为准\n安排更新：${data.optString("configuration_updated_at")}"
                box.removeAllViews()
                val priority = listOf("market_review", "volume_price", "combined_pair", "limitup_single", "early_pair", "late_pair", "capital_behavior", "low_position", "dragon_tiger", "low_dragon")
                val ordered = (0 until rows.length()).mapNotNull { rows.optJSONObject(it) }.sortedBy { task ->
                    val index = priority.indexOf(task.optString("id"))
                    if (index < 0) 100 else index
                }
                for (task in ordered) {
                    val taskId = task.optString("id")
                    if (taskId == "quant_research") continue
                    val title = task.optString("title")
                    val wrapper = LinearLayout(this).apply {
                        orientation = LinearLayout.VERTICAL; setPadding(0, dp(10), 0, dp(16))
                    }
                    val appOnly = task.optString("execution_mode") == "app_only_on_demand"
                    wrapper.addView(label(title + (if (appOnly) " · App独立研究" else if (task.optBoolean("one_time")) " · 一次性" else ""), 16f, true))
                    wrapper.addView(label(task.optString("schedule_text"), 12f))
                    wrapper.addView(label(task.optString("summary"), 13f))
                    val latest = task.optJSONObject("last_run")
                    wrapper.addView(label(if (latest == null) "未收到执行记录" else renderEvent(latest), 12f))
                    wrapper.addView(label("已归档 ${task.optInt("report_count")} 篇报告", 12f))
                    wrapper.addView(action("查看对应报告") {
                        researchCode = ""; researchStockName = ""
                        researchTask = taskId; researchTaskTitle = title; openResearchArchive()
                    })
                    val history = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL; visibility = View.GONE }
                    val records = action("查看执行记录") { }
                    records.setOnClickListener {
                        if (history.visibility == View.VISIBLE) { history.visibility = View.GONE; return@setOnClickListener }
                        records.isEnabled = false
                        fetch("/api/task-runs?task=$taskId&limit=20") { result, _ ->
                            records.isEnabled = true; history.removeAllViews(); history.visibility = View.VISIBLE
                            if (result == null || !result.optBoolean("ok")) {
                                history.addView(label("执行回执暂不可用。", 12f)); return@fetch
                            }
                            if (result.optBoolean("_offline")) history.addView(label("离线缓存", 11f))
                            val events = result.optJSONArray("items") ?: JSONArray()
                            if (events.length() == 0) history.addView(label("暂无可核验执行记录；历史报告可单独查看。", 12f))
                            for (j in 0 until events.length()) history.addView(label(renderEvent(events.getJSONObject(j)), 12f))
                            if (result.optBoolean("has_more")) history.addView(label("此处显示最近20条，完整研究保存在历史报告中。", 11f))
                        }
                    }
                    wrapper.addView(records); wrapper.addView(history); box.addView(wrapper)
                }
            }
        }
        taskRefreshAction = { load() }
        parent.addView(action("刷新任务状态") { load() })
        load()
    }
    private fun recommendationCard() {
        val parent = card("每日双标 · 当前有效候选")
        parent.addView(label("置顶显示最新盘后综合双标；T+2交易日起自动移出。历史数据永久保留用于验证。", 12f))
        parent.addView(label("新增建仓观察价位提醒：交易时段核验带时间戳的现价，进入计划区间时弹窗；复杂的回踩、量能和板块条件仍须自行逐项核验。", 12f))
        val status = label("正在核对有效交易日与候选…", 12f)
        parent.addView(status)
        val box = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        parent.addView(box)
        fun load() {
            fetch("/api/recommendations/active") { data, _ ->
                box.removeAllViews()
                if (data == null || !data.optBoolean("ok")) {
                    status.text = "有效推荐暂不可用，未使用过期数据替代。"
                    return@fetch
                }
                val rows = data.optJSONArray("items") ?: JSONArray()
                status.text = (if (data.optBoolean("_offline")) "离线缓存（请联网核对有效期） · " else "") +
                    if (rows.length() == 0) "当前没有有效的盘后双标 · 不强行推荐" else "当前有效 ${rows.length()} 只 · T+2自动下架"
                for (i in 0 until rows.length()) {
                    val row = rows.getJSONObject(i)
                    val code = row.optString("code")
                    box.addView(label("${row.optString("date")} · T+1条件观察", 12f))
                    box.addView(label("${row.optString("name")}  $code", 17f, true).apply {
                        setOnClickListener { openStock(code) }
                    })
                    box.addView(label("理由：${row.optString("reason")}", 13f))
                    if (row.optString("trigger").isNotBlank())
                        box.addView(label("介入条件：${row.optString("trigger")}", 12f))
                    if (row.optString("invalid").isNotBlank())
                        box.addView(label("失效条件：${row.optString("invalid")}", 12f))
                    val recordId = row.optString("id")
                    if (recordId.isNotBlank()) {
                        val follow = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
                        box.addView(action("查看T+1 / T+2 / T+3 / T+5 / T+10卖出跟踪") {
                            follow.removeAllViews()
                            follow.addView(label("正在核验历史日线…", 12f))
                            fetch("/api/recommendations/$recordId/performance") { performance, _ ->
                                follow.removeAllViews()
                                if (performance == null || !performance.optBoolean("ok")) {
                                    follow.addView(label("跟踪数据暂不可用，请稍后重试。", 12f))
                                    return@fetch
                                }
                                if (performance.optString("status") != "price_observation") {
                                    follow.addView(label("暂不计算收益：${performance.optString("note", performance.optString("status"))}", 12f))
                                    return@fetch
                                }
                                follow.addView(label("以下是参考价后的价格观察，不代表实际买入或可实现收益。", 12f))
                                val points = performance.optJSONArray("points") ?: JSONArray()
                                for (j in 0 until points.length()) {
                                    val point = points.optJSONObject(j) ?: continue
                                    val horizon = point.optInt("horizon")
                                    if (horizon !in listOf(1, 2, 3, 5, 10)) continue
                                    if (point.optString("status") != "observed") {
                                        follow.addView(label("T+$horizon · 尚未到期", 12f))
                                    } else {
                                        follow.addView(label("T+$horizon · ${point.optString("date")} · 收盘 ${pctText(point.optDouble("close_pct"))} · 区间最高 ${pctText(point.optDouble("mfe_pct"))} · 区间最低 ${pctText(point.optDouble("mae_pct"))}", 12f))
                                    }
                                }
                            }
                        })
                        box.addView(follow)
                    }
                }
            }
        }
        parent.addView(action("刷新当前双标") { load() })
        load()
    }
    private fun backtestCard() {
        val parent = card("最近30交易日 · 历史验证")
        parent.addView(label("日线放量突破代理模型 · 与盘中三模型分别验证", 12f))
        val input = codeInput(); input.setText(selectedCode); parent.addView(input)
        val holding = Spinner(this)
        val horizons = listOf(1, 2, 3, 5, 10)
        holding.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item,
            horizons.map { "买入后第${it}个交易日开盘退出" })
        holding.setSelection(1); parent.addView(holding)
        val cost = Spinner(this)
        val costs = listOf(10, 20, 40)
        cost.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item,
            costs.map { "综合成本假设 ${it} 基点（${numText(it / 100.0)}%）" })
        cost.setSelection(1); parent.addView(cost)
        val status = label("输入代码后运行；数据不足会明确显示。", 12f); parent.addView(status)
        val results = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }; parent.addView(results)
        val run = action("运行30交易日验证") { }
        var generation = 0
        run.setOnClickListener { checked(input) { code ->
            val id = ++generation
            status.text = "正在读取完整日线并验证…"; results.removeAllViews(); run.isEnabled = false
            fetch("/api/stocks/$code/backtest?days=30&holding=${horizons[holding.selectedItemPosition]}&cost_bps=${costs[cost.selectedItemPosition]}") { data, _ ->
                if (id != generation) return@fetch
                run.isEnabled = true
                if (data == null || !data.optBoolean("ok")) { status.text = "日线数据暂不可用，未生成回测结果。"; return@fetch }
                val stats = data.optJSONObject("stats") ?: JSONObject()
                status.text = "${data.optString("window_start")} — ${data.optString("window_end")}\n"+
                    "信号 ${data.optInt("signal_count")} · 已退出 ${data.optInt("completed_count")} · 待后续 ${data.optInt("pending_count")} · 无法买入 ${data.optInt("unavailable_count")}"
                textRow(results, "完成样本胜率", numText(stats.optDouble("win_rate_pct")) + "%")
                textRow(results, "平均净收益", pctText(stats.optDouble("mean_net_pct")), stats.optDouble("mean_net_pct"))
                textRow(results, "中位净收益", pctText(stats.optDouble("median_net_pct")), stats.optDouble("median_net_pct"))
                results.addView(label("规则 ${data.optString("model")} · 数据 ${data.optString("source")}", 11f))
                val trades = data.optJSONArray("trades") ?: JSONArray()
                val states = mapOf("pending_entry" to "待买入交易日", "pending_exit" to "待退出 / 无法退出", "entry_unavailable" to "开盘无法买入")
                for (i in (0 until trades.length()).reversed().take(15)) {
                    val t = trades.getJSONObject(i)
                    val outcome = if (t.optString("status") == "completed") "净收益 ${pctText(t.optDouble("net_pct"))}" else states[t.optString("status")].orEmpty()
                    results.addView(label("${t.optString("date")} · $outcome", 12f))
                }
                val notes = data.optJSONArray("notes") ?: JSONArray()
                for (i in 0 until notes.length()) results.addView(label(notes.optString(i), 11f))
            }
        } }
        parent.addView(run)
    }
    inner class NavIcon(private val kind: Int, private val tint: Int) : View(this) {
        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            canvas.save(); canvas.scale(width / 24f, height / 24f)
            val p = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = tint; style = Paint.Style.STROKE; strokeWidth = 1.8f; strokeJoin = Paint.Join.ROUND; strokeCap = Paint.Cap.ROUND }
            val path = Path()
            when(kind) {
                0 -> { path.moveTo(3f, 10f); path.lineTo(12f, 3f); path.lineTo(21f, 10f); path.moveTo(5f, 9f); path.lineTo(5f, 21f); path.lineTo(10f,21f); path.lineTo(10f,15f); path.lineTo(14f,15f); path.lineTo(14f,21f); path.lineTo(19f,21f); path.lineTo(19f,9f) }
                1 -> { path.moveTo(12f,3f); path.lineTo(15f,9f); path.lineTo(22f,10f); path.lineTo(17f,15f); path.lineTo(18f,22f); path.lineTo(12f,19f); path.lineTo(6f,22f); path.lineTo(7f,15f); path.lineTo(2f,10f); path.lineTo(9f,9f); path.close() }
                2 -> { canvas.drawRoundRect(4f,3f,20f,21f,2f,2f,p); for(y in listOf(8f,12f,16f)) canvas.drawLine(8f,y,16f,y,p) }
                else -> { path.moveTo(3f,4f); path.lineTo(3f,21f); path.lineTo(22f,21f); canvas.drawRect(7f,12f,10f,18f,p); canvas.drawRect(13f,8f,16f,18f,p); canvas.drawRect(19f,4f,22f,18f,p) }
            }
            canvas.drawPath(path,p); canvas.restore()
        }
    }
    inner class MinuteChart : View(this) {
        private val p = Paint(Paint.ANTI_ALIAS_FLAG)
        private var prices = emptyList<Float>()
        private var volumes = emptyList<Float>()
        private var times = emptyList<String>()
        fun setBars(bars: JSONArray) {
            val rows = (0 until bars.length()).mapNotNull { bars.optJSONObject(it) }
            val day = rows.lastOrNull()?.optString("time")?.take(10)
            val points = rows.filter { it.optString("time").take(10) == day && it.optDouble("close").isFinite() && it.optDouble("close") > 0 }
            prices = points.map { it.optDouble("close").toFloat() }
            volumes = points.map { it.optDouble("volume", 0.0).let { v -> if (v.isFinite()) v.coerceAtLeast(0.0).toFloat() else 0f } }
            times = points.map { it.optString("time").substringAfter(" ").take(5) }
            invalidate()
        }
        override fun onDraw(c: Canvas) {
            super.onDraw(c)
            c.drawColor(Color.WHITE)
            val left = dp(45).toFloat(); val right = width - dp(8).toFloat()
            val top = dp(14).toFloat(); val bottom = height * .72f
            p.color = Color.rgb(224, 231, 239); p.strokeWidth = 1f
            for (i in 0..2) { val y = top + (bottom-top)*i/2; c.drawLine(left,y,right,y,p) }
            if (prices.isEmpty()) {
                p.color = muted; p.textSize = dp(13).toFloat()
                c.drawText("暂无分时数据", left + dp(12), (top+bottom)/2, p); return
            }
            val lo = prices.minOrNull() ?: return; val hi = prices.maxOrNull() ?: return
            val range = (hi-lo).coerceAtLeast(.01f)
            p.color = Color.GRAY; p.textSize = dp(10).toFloat()
            c.drawText(String.format("%.2f",hi),0f,top+dp(4),p)
            c.drawText(String.format("%.2f",lo),0f,bottom,p)
            val maxVol = (volumes.maxOrNull() ?: 1f).coerceAtLeast(1f)
            for (i in prices.indices) {
                val x = left + (right-left)*i/maxOf(1, prices.size-1)
                val y = bottom - (prices[i]-lo)/range*(bottom-top)
                if (prices.size == 1) { p.color = Color.rgb(39,111,207); c.drawCircle(x,y,dp(3).toFloat(),p) }
                if (i > 0) {
                    val px = left + (right-left)*(i-1)/maxOf(1, prices.size-1)
                    val py = bottom - (prices[i-1]-lo)/range*(bottom-top)
                    p.color = Color.rgb(39, 111, 207); p.strokeWidth = dp(2).toFloat()
                    c.drawLine(px,py,x,y,p)
                }
                p.color = Color.rgb(166, 192, 221)
                p.strokeWidth = maxOf(1f,(right-left)/prices.size*.7f)
                c.drawLine(x,height-dp(22).toFloat(),x,height-dp(22)-volumes[i]/maxVol*(height-bottom-dp(34)),p)
            }
            p.color = Color.GRAY; p.textSize = dp(10).toFloat()
            c.drawText(times.first(),left,height-dp(4).toFloat(),p)
            c.drawText(times.last(),right-dp(30),height-dp(4).toFloat(),p)
        }
    }
}
