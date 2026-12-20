package io.github.serifdrms.heyclaude

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import io.github.serifdrms.heyclaude.ui.HomeScreen
import io.github.serifdrms.heyclaude.ui.RecordScreen
import io.github.serifdrms.heyclaude.ui.theme.HeyClaudeTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            HeyClaudeTheme {
                // Two screens only, so a flag is enough; no navigation library needed.
                var recording by rememberSaveable { mutableStateOf(false) }
                if (recording) {
                    RecordScreen(onBack = { recording = false })
                } else {
                    HomeScreen(onOpenRecorder = { recording = true })
                }
            }
        }
    }
}
