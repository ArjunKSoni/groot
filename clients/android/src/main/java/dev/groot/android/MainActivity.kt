package dev.groot.android

import android.Manifest
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter
import android.graphics.Bitmap
import android.graphics.Color as PixelColor

private val green = androidx.compose.ui.graphics.Color(0xFF2F7A3D)
private val page = androidx.compose.ui.graphics.Color(0xFFF5F8F3)

class MainActivity : ComponentActivity() {
    private lateinit var speech: AssistantSpeech
    private val askMic = registerForActivityResult(ActivityResultContracts.RequestPermission()) { allowed -> if (allowed) speech.listen() }
    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) {}
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        GrootRuntime.prepare(applicationContext)
        lifecycleScope.launch(Dispatchers.IO) { runCatching { GrootRuntime.start(this@MainActivity) } }
        speech = AssistantSpeech(this) { phrase -> askQuestion(phrase) }
        intent?.getStringExtra("reminder")?.let { startActivity(Intent(this, MainActivity::class.java).putExtra("question", "Remind me about $it")) }
        setContent { GrootApp(::askQuestion, { askMic.launch(Manifest.permission.RECORD_AUDIO) }, speech::speak, ::setConnected, ::chatGptSignIn) }
        handleAssistIntent(intent)
        handleSharedText(intent)
        if (getSharedPreferences("groot", MODE_PRIVATE).getBoolean("stay_connected", false)) startConnectedService()
    }
    override fun onNewIntent(intent: Intent) { super.onNewIntent(intent); setIntent(intent); handleAssistIntent(intent); handleSharedText(intent) }
    private fun handleAssistIntent(intent: Intent?) {
        if (intent?.action != Intent.ACTION_ASSIST) return
        val text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString()
        if (!text.isNullOrBlank()) lifecycleScope.launch { askQuestion(text) }
    }
    private fun handleSharedText(intent: Intent?) {
        if (intent?.action != Intent.ACTION_SEND || intent.type != "text/plain") return
        val text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString()
        if (!text.isNullOrBlank()) askQuestion("What is this about?", text)
    }
    private fun startConnectedService() {
        if (android.os.Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        androidx.core.content.ContextCompat.startForegroundService(this, Intent(this, ConnectedService::class.java))
    }
    private fun setConnected(enabled: Boolean) {
        getSharedPreferences("groot", MODE_PRIVATE).edit().putBoolean("stay_connected", enabled).apply()
        if (enabled) startConnectedService() else stopService(Intent(this, ConnectedService::class.java))
    }
    private fun chatGptSignIn() {
        lifecycleScope.launch(Dispatchers.IO) {
            runCatching {
                GrootRuntime.ensure()
                val python = com.chaquo.python.Python.getInstance().getModule("groot_android")
                val url = python.callAttr("begin_chatgpt_sign_in").toString()
                withContext(Dispatchers.Main) { startActivity(Intent(Intent.ACTION_VIEW, android.net.Uri.parse(url))) }
                while (true) {
                    kotlinx.coroutines.delay(1500)
                    if (python.callAttr("finish_chatgpt_sign_in").toString().toBoolean()) break
                }
            }
        }
    }
    private fun askQuestion(text: String, shared: String? = null) {
        lifecycleScope.launch {
            runCatching { withContext(Dispatchers.IO) { GrootRuntime.ensure(); Api.call("POST", "/events", JSONObject().put("text", text).put("about", shared).put("client", "android").put("can_fill", false).put("can_control", false)) } }
                .onSuccess { if (it != null) getSharedPreferences("groot", MODE_PRIVATE).edit().putString("last_answer", it.optString("answer")).apply() }
        }
    }
}

private object Api {
    private fun request(method: String, path: String, body: JSONObject? = null): String {
        GrootRuntime.ensure()
        val python = com.chaquo.python.Python.getInstance().getModule("groot_android")
        return python.callAttr("request", method, path, body?.toString() ?: "").toString()
    }

    fun rows(path: String) = JSONArray(request("GET", path)).toJsonObjects()

    fun call(method: String, path: String, body: JSONObject? = null): JSONObject? {
        val result = request(method, path, body)
        return if (result == "null" || result.isBlank()) null else JSONObject(result)
    }
}

@Composable
private fun <T : Any> LoadedPage(
    title: String,
    refresh: Int,
    load: () -> T,
    content: @Composable (T) -> Unit
) {
    var retry by remember { mutableIntStateOf(0) }
    var result by remember(refresh, retry) { mutableStateOf<Result<T>?>(null) }
    LaunchedEffect(refresh, retry) {
        result = try {
            Result.success(withContext(Dispatchers.IO) { load() })
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            Result.failure(error)
        }
    }
    val loaded = result
    when {
        loaded == null -> {
            LinearProgressIndicator(Modifier.fillMaxWidth())
            Text("Loading $title…", Modifier.padding(vertical = 16.dp))
        }
        loaded.isFailure -> {
            Text("Couldn’t load $title. Try again in a moment.")
            Button(onClick = { retry++ }) { Text("Try again") }
        }
        else -> content(loaded.getOrThrow())
    }
}

@Composable
private fun GrootApp(ask: (String) -> Unit, voice: () -> Unit, speak: (String) -> Unit, connected: (Boolean) -> Unit, signIn: () -> Unit) {
    var tab by remember { mutableStateOf("Ask") }
    var prompt by remember { mutableStateOf("") }
    var answer by remember { mutableStateOf("") }
    var busy by remember { mutableStateOf(false) }
    var refresh by remember { mutableIntStateOf(0) }
    var code by remember { mutableStateOf("") }
    val keyboard = LocalSoftwareKeyboardController.current
    val scope = rememberCoroutineScope()
    val messages = remember { SnackbarHostState() }
    fun change(method: String, path: String) {
        scope.launch {
            try {
                withContext(Dispatchers.IO) { Api.call(method, path) }
                refresh++
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                messages.showSnackbar("Couldn’t confirm the change. Refresh before trying again.")
            }
        }
    }
    fun submit(text: String = prompt) {
        if (text.isBlank() || busy) return
        busy = true
        answer = "Groot is thinking…"
        scope.launch(Dispatchers.IO) {
            val response = runCatching { Api.call("POST", "/events", JSONObject().put("text", text).put("client", "android")) }
            withContext(Dispatchers.Main) {
                answer = response.fold({ it?.optString("answer", "Groot is ready.") ?: "No reply yet." }, { "Groot could not answer. ${it.message ?: "Check your connection."}" })
                busy = false
                prompt = ""
                keyboard?.hide()
                if (!response.isFailure) speak(answer)
                refresh++
            }
        }
    }
    MaterialTheme(colorScheme = lightColorScheme(primary = green, background = page, surface = androidx.compose.ui.graphics.Color.White)) {
        Scaffold(snackbarHost = { SnackbarHost(messages) }, containerColor = page, topBar = { Surface(color = androidx.compose.ui.graphics.Color.White) { Row(Modifier.fillMaxWidth().padding(horizontal = 20.dp, vertical = 15.dp), verticalAlignment = Alignment.CenterVertically) { Text("Groot", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.SemiBold, color = green); Spacer(Modifier.weight(1f)); Text("●", color = green); Spacer(Modifier.width(8.dp)); Text("On this phone", style = MaterialTheme.typography.labelLarge) } } }, bottomBar = {

            NavigationBar(containerColor = androidx.compose.ui.graphics.Color.White) {
                listOf("Ask", "Today", "Board", "Devices").forEach { label -> NavigationBarItem(selected = tab == label, onClick = { tab = label; refresh++ }, icon = { Text(when (label) { "Ask" -> "✳"; "Today" -> "✓"; "Board" -> "▤"; else -> "◉" }) }, label = { Text(label) }) }
            }
        }) { inset ->
            Column(Modifier.fillMaxSize().padding(inset).padding(horizontal = 18.dp, vertical = 12.dp)) {
                when (tab) {
                    "Ask" -> {
                        Text("Ask Groot", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Medium)
                        Spacer(Modifier.height(12.dp))
                        Surface(Modifier.weight(1f).fillMaxWidth(), shape = RoundedCornerShape(24.dp), color = androidx.compose.ui.graphics.Color.White) {
                            Column(Modifier.padding(20.dp)) {
                                if (answer.isBlank()) Text("Your assistant is here, even when your other devices are away.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                                else Text(answer, style = MaterialTheme.typography.bodyLarge)
                            }
                        }
                        Spacer(Modifier.height(10.dp))
                        Surface(shape = RoundedCornerShape(24.dp), color = androidx.compose.ui.graphics.Color.White) {
                            Row(Modifier.fillMaxWidth().padding(start = 16.dp, end = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                                TextField(prompt, { prompt = it }, Modifier.weight(1f), placeholder = { Text("Ask anything…") }, maxLines = 4, keyboardActions = KeyboardActions(onSend = { submit() }))
                                IconButton(onClick = voice) { Text("🎙") }
                                IconButton(onClick = { submit() }, enabled = !busy && prompt.isNotBlank()) { Text("➤", color = green) }
                            }
                        }
                    }
                    "Today" -> LoadedPage("Today", refresh, {
                        Triple(Api.rows("/todos"), Api.rows("/reminders"), Api.rows("/actions"))
                    }) { (todos, reminders, actions) ->
                        TodayPage(todos, reminders, actions) { path ->
                            change(if (path.startsWith("/reminders/")) "DELETE" else "POST", path)
                        }
                    }
                    "Board" -> LoadedPage("Board", refresh, {
                        requireNotNull(Api.call("GET", "/board")).getJSONArray("cards").toJsonObjects()
                    }) { cards -> BoardPage(cards, ::change) }
                    else -> LoadedPage("Devices", refresh, {
                        requireNotNull(Api.call("GET", "/devices")).getJSONArray("devices").toJsonObjects()
                    }) { devices ->
                        DevicesPage(devices, code, { code = it }, { refresh++ }, connected, signIn)
                    }
                }
            }
        }
    }
}

@Composable
private fun TodayPage(
    todos: List<JSONObject>,
    reminders: List<JSONObject>,
    actions: List<JSONObject>,
    done: (String) -> Unit
) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { Text("Today", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Medium) }
        item { Text("To-dos", style = MaterialTheme.typography.titleMedium) }
        items(todos) { row -> Card { Row(Modifier.fillMaxWidth().padding(15.dp), verticalAlignment = Alignment.CenterVertically) { Text(row.optString("text"), Modifier.weight(1f)); TextButton(onClick = { done("/todos/${row.optString("id")}/done") }) { Text("Done") } } } }
        item { Text("Reminders", style = MaterialTheme.typography.titleMedium) }
        items(reminders) { row -> Card { Row(Modifier.fillMaxWidth().padding(15.dp), verticalAlignment = Alignment.CenterVertically) { Column(Modifier.weight(1f)) { Text(row.optString("text")); Text(row.optString("at"), style = MaterialTheme.typography.labelMedium) }; TextButton(onClick = { done("/reminders/${row.optString("id")}") }) { Text("Cancel") } } } }
        item { Text("Waiting for your yes", style = MaterialTheme.typography.titleMedium) }
        items(actions) { row -> Card { Column(Modifier.padding(15.dp)) { Text(row.optString("tool")); Text(row.optJSONObject("arguments")?.toString(2) ?: ""); Row { TextButton(onClick = { done("/actions/${row.optString("id")}/confirm") }) { Text("Confirm") }; TextButton(onClick = { done("/actions/${row.optString("id")}/reject") }) { Text("Reject") } } } } }
    }
}

@Composable
private fun BoardPage(cards: List<JSONObject>, change: (String, String) -> Unit) {
    LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        item { Text("Board", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Medium) }
        if (cards.isEmpty()) item { Text("Your board is empty.") }
        items(cards) { card ->
            Card { Column(Modifier.fillMaxWidth().padding(16.dp)) { Text(card.optString("title"), style = MaterialTheme.typography.titleMedium); card.optJSONArray("blocks")?.toJsonObjects()?.forEach { Text(it.optString("text", it.toString()), Modifier.padding(top = 8.dp)) }; Row { TextButton(onClick = { change("POST", "/board/cards/${card.optString("id")}/keep") }) { Text(if (card.optBoolean("kept")) "Kept" else "Keep") }; TextButton(onClick = { change("DELETE", "/board/cards/${card.optString("id")}") }) { Text("Remove") } } } }
        }
    }
}

@Composable
private fun DevicesPage(devices: List<JSONObject>, code: String, setCode: (String) -> Unit, reload: () -> Unit, connected: (Boolean) -> Unit, signIn: () -> Unit) {
    val context = LocalContext.current
    var problem by remember { mutableStateOf("") }
    var invitation by remember { mutableStateOf("") }
    val scope = rememberCoroutineScope()
    fun submitCode(join: Boolean) {
        problem = ""
        scope.launch {
            try {
                if (join) {
                    withContext(Dispatchers.IO) {
                        Api.call("POST", "/devices/join", JSONObject().put("code", code))
                    }
                    setCode("")
                    reload()
                } else {
                    invitation = withContext(Dispatchers.IO) {
                        requireNotNull(Api.call("POST", "/devices/invitation")).getString("code")
                    }
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                problem = if (join) "Couldn’t join. Check the code and try again."
                    else "Couldn’t create a join code. Try again in a moment."
            }
        }
    }
    Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text("Devices", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Medium)
        devices.forEach { device ->
            Card {
                Column(Modifier.padding(15.dp)) {
                    Text(device.optString("name"), style = MaterialTheme.typography.titleMedium)
                    Text(device.optString("system") + if (device.optBoolean("live")) " · here now" else " · last seen")
                    val capabilities = device.optJSONArray("can")
                    if (capabilities != null && capabilities.length() > 0) {
                        Text((0 until capabilities.length()).joinToString { capabilities.optString(it) })
                    }
                }
            }
        }
        Button(onClick = { submitCode(false) }) { Text("Make join code") }
        if (problem.isNotBlank()) Text(problem, color = MaterialTheme.colorScheme.error)
        if (invitation.isNotBlank()) {
            Text("Scan this code from the other device", style = MaterialTheme.typography.labelLarge)
            QrCode(invitation)
            Text(invitation, style = MaterialTheme.typography.bodySmall)
        }
        OutlinedTextField(code, setCode, Modifier.fillMaxWidth(), label = { Text("Join code from another Groot") })
        Button(onClick = { submitCode(true) }, enabled = code.isNotBlank()) { Text("Join devices") }
        Text("This phone stays local. Work that needs Claude Code or Codex waits for an available computer.", style = MaterialTheme.typography.bodySmall)
        var stayConnected by remember { mutableStateOf(false) }
        LaunchedEffect(Unit) { stayConnected = context.getSharedPreferences("groot", android.content.Context.MODE_PRIVATE).getBoolean("stay_connected", false) }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Stay connected", Modifier.weight(1f))
            Switch(checked = stayConnected, onCheckedChange = { stayConnected = it; connected(it) })
        }
        Text("Keeps a quiet notification while Groot checks for device changes and schedules reminders. Android may ask to exempt Groot from battery saving.", style = MaterialTheme.typography.bodySmall)
        Text("Model sign-in", style = MaterialTheme.typography.titleMedium)
        Text("ChatGPT can use its own sign-in on this phone. API keys synced from your other devices work here too.", style = MaterialTheme.typography.bodySmall)
        OutlinedButton(onClick = signIn) { Text("Sign in with ChatGPT") }
        Text("Call Groot from anywhere", style = MaterialTheme.typography.titleMedium)
        OutlinedButton(onClick = {
            val role = context.getSystemService(android.app.role.RoleManager::class.java)
            if (role.isRoleAvailable(android.app.role.RoleManager.ROLE_ASSISTANT)) {
                context.startActivity(role.createRequestRoleIntent(android.app.role.RoleManager.ROLE_ASSISTANT))
            }
        }) { Text("Set Groot as phone assistant") }
        Text("Assistant gesture and speech access are managed by Android. You can keep using Groot from its icon if the phone maker reserves the gesture.", style = MaterialTheme.typography.bodySmall)
    }
}

private fun JSONArray.toJsonObjects(): List<JSONObject> = (0 until length()).mapNotNull { optJSONObject(it) }


@Composable
private fun QrCode(value: String) {
    val bitmap = remember(value) {
        val matrix = QRCodeWriter().encode(value, BarcodeFormat.QR_CODE, 320, 320)
        Bitmap.createBitmap(matrix.width, matrix.height, Bitmap.Config.RGB_565).also { image ->
            for (y in 0 until matrix.height) for (x in 0 until matrix.width) image.setPixel(x, y, if (matrix[x, y]) PixelColor.BLACK else PixelColor.WHITE)
        }
    }
    Image(bitmap.asImageBitmap(), contentDescription = "Groot device invitation QR code", modifier = Modifier.size(220.dp))
}
