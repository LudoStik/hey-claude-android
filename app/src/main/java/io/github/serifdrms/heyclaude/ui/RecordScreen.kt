package io.github.serifdrms.heyclaude.ui

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleStartEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import io.github.serifdrms.heyclaude.R
import io.github.serifdrms.heyclaude.recording.RecordingCategory
import io.github.serifdrms.heyclaude.recording.RecordingSession
import io.github.serifdrms.heyclaude.recording.RecordingSession.ClipQuality
import io.github.serifdrms.heyclaude.recording.RecordingSession.Phase
import io.github.serifdrms.heyclaude.service.ListenerService
import io.github.serifdrms.heyclaude.service.ListenerState
import io.github.serifdrms.heyclaude.service.ListenerStatus
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlin.math.log10
import kotlin.math.roundToInt

/**
 * Records "Hey Claude" clips and negative examples for training a personal model.
 * Files go to Download/HeyClaude/ on the phone.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun RecordScreen(onBack: () -> Unit) {
    val context = LocalContext.current
    val session = remember { RecordingSession(context) }
    val state by session.state.collectAsStateWithLifecycle()

    var category by rememberSaveable { mutableStateOf(RecordingCategory.WAKE_WORD) }
    var note by rememberSaveable { mutableStateOf("") }
    val counts = remember { mutableStateMapOf<RecordingCategory, Int>() }
    var stoppedListener by remember { mutableStateOf(false) }

    val micGranted = context.checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
    val busy = state.phase != Phase.IDLE

    // The screen must stay on: Android cuts the microphone of a locked phone.
    val view = LocalView.current
    DisposableEffect(Unit) {
        view.keepScreenOn = true
        // Only one listener at a time: stop the wake word service while recording.
        val status = ListenerState.status.value
        if (status != ListenerStatus.Stopped && status !is ListenerStatus.Error) {
            ListenerService.stop(context)
            stoppedListener = true
        }
        onDispose {
            view.keepScreenOn = false
            session.shutdown()
        }
    }

    // Android silences the microphone of apps in the background, so leaving the screen
    // (home button, screen lock) ends the take instead of recording silence.
    LifecycleStartEffect(Unit) {
        onStopOrDispose { session.stop() }
    }

    LaunchedEffect(state.savedThisSession) {
        val fresh = withContext(Dispatchers.IO) { RecordingCategory.entries.associateWith { session.count(it) } }
        counts.putAll(fresh)
    }

    fun leave() {
        session.stop()
        onBack()
    }
    BackHandler(onBack = ::leave)

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.rec_title)) },
                navigationIcon = { TextButton(onClick = ::leave) { Text(stringResource(R.string.rec_back)) } },
            )
        },
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(stringResource(R.string.rec_intro), style = MaterialTheme.typography.bodyMedium)
            if (stoppedListener) {
                Text(
                    stringResource(R.string.rec_listener_stopped),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            Card(Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text(stringResource(R.string.rec_what), style = MaterialTheme.typography.titleMedium)
                    RecordingCategory.entries.forEach { c ->
                        CategoryRow(
                            title = categoryTitle(c),
                            description = categoryDescription(c),
                            count = counts[c] ?: -1,
                            selected = category == c,
                            enabled = !busy,
                        ) { category = c }
                    }
                    OutlinedTextField(
                        value = note,
                        onValueChange = { note = it.take(24) },
                        label = { Text(stringResource(R.string.rec_note_label)) },
                        placeholder = { Text(stringResource(R.string.rec_note_hint)) },
                        singleLine = true,
                        enabled = !busy,
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Done),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            }

            PhaseCard(state, category)

            if (busy) {
                OutlinedButton(onClick = { session.stop() }, modifier = Modifier.fillMaxWidth()) {
                    Text(stringResource(if (category.isWakeWord) R.string.rec_stop_series else R.string.rec_stop_save))
                }
            } else {
                Button(
                    onClick = { session.start(category, note) },
                    enabled = micGranted,
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text(stringResource(if (category.isWakeWord) R.string.rec_start_series else R.string.rec_start_long))
                }
                if (!micGranted) Text(stringResource(R.string.start_needs_mic), style = MaterialTheme.typography.bodySmall)
            }

            if (state.lastUri != null) {
                OutlinedButton(onClick = { session.deleteLast() }, modifier = Modifier.fillMaxWidth()) {
                    Text(stringResource(R.string.rec_delete_last))
                }
            }

            state.error?.let {
                Text(
                    stringResource(R.string.rec_error, it),
                    color = MaterialTheme.colorScheme.error,
                    style = MaterialTheme.typography.bodyMedium,
                )
            }

            Text(
                stringResource(R.string.rec_where),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Text(
                stringResource(R.string.rec_tips),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(16.dp))
        }
    }
}

@Composable
private fun PhaseCard(state: RecordingSession.State, category: RecordingCategory) {
    val speaking = state.phase == Phase.SPEAK || state.phase == Phase.RECORDING
    val colors = if (speaking) {
        CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer)
    } else {
        CardDefaults.cardColors()
    }
    Card(Modifier.fillMaxWidth(), colors = colors) {
        Column(
            Modifier
                .fillMaxWidth()
                .padding(16.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            val big = when (state.phase) {
                Phase.IDLE -> stringResource(R.string.rec_phase_idle)
                Phase.GET_READY -> stringResource(R.string.rec_phase_ready)
                Phase.SPEAK -> stringResource(R.string.rec_phase_speak)
                Phase.PAUSE -> stringResource(R.string.rec_phase_pause)
                Phase.RECORDING -> stringResource(
                    R.string.rec_phase_recording,
                    state.elapsedMs / 60_000, (state.elapsedMs / 1000) % 60,
                )
            }
            Text(big, fontSize = 28.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)

            val db = if (state.level > 0f) (20 * log10(state.level)).roundToInt() else -90
            LinearProgressIndicator(
                progress = { ((db + 60).coerceIn(0, 60)) / 60f },
                modifier = Modifier.fillMaxWidth(),
            )
            Text(stringResource(R.string.rec_level, db), style = MaterialTheme.typography.bodySmall)

            Text(
                stringResource(R.string.rec_saved_session, state.savedThisSession),
                style = MaterialTheme.typography.bodyMedium,
            )
            state.lastQuality?.let { q ->
                val (text, isProblem) = when (q) {
                    ClipQuality.OK -> stringResource(R.string.rec_quality_ok) to false
                    ClipQuality.QUIET -> stringResource(
                        if (category.isWakeWord) R.string.rec_quality_quiet else R.string.rec_quality_quiet_long,
                    ) to true
                    ClipQuality.CLIPPED -> stringResource(R.string.rec_quality_clipped) to true
                }
                Text(
                    text,
                    style = MaterialTheme.typography.bodySmall,
                    color = if (isProblem) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}

@Composable
private fun CategoryRow(
    title: String,
    description: String,
    count: Int,
    selected: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier
            .fillMaxWidth()
            .selectable(selected = selected, enabled = enabled, role = Role.RadioButton, onClick = onClick),
    ) {
        RadioButton(selected = selected, onClick = null, enabled = enabled)
        Spacer(Modifier.width(8.dp))
        Column(Modifier.weight(1f)) {
            Text(title, style = MaterialTheme.typography.bodyLarge)
            Text(
                description,
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        if (count >= 0) {
            Spacer(Modifier.width(8.dp))
            Text("$count", style = MaterialTheme.typography.titleMedium)
        }
    }
}

@Composable
private fun categoryTitle(c: RecordingCategory): String = stringResource(
    when (c) {
        RecordingCategory.WAKE_WORD -> R.string.rec_cat_wake
        RecordingCategory.WAKE_WORD_TEST -> R.string.rec_cat_wake_test
        RecordingCategory.SPEECH -> R.string.rec_cat_speech
        RecordingCategory.NOISE -> R.string.rec_cat_noise
    },
)

@Composable
private fun categoryDescription(c: RecordingCategory): String = stringResource(
    when (c) {
        RecordingCategory.WAKE_WORD -> R.string.rec_cat_wake_desc
        RecordingCategory.WAKE_WORD_TEST -> R.string.rec_cat_wake_test_desc
        RecordingCategory.SPEECH -> R.string.rec_cat_speech_desc
        RecordingCategory.NOISE -> R.string.rec_cat_noise_desc
    },
)
