package ma.casainvestradar.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

@Composable
fun Header(title: String, subtitle: String? = null, onBack: (() -> Unit)? = null) {
    Row(
        modifier = Modifier.fillMaxWidth().statusBarsPadding().padding(horizontal = 8.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (onBack != null) {
            IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Retour") }
        } else {
            Spacer(Modifier.width(8.dp))
        }
        Column(Modifier.weight(1f)) {
            Text(title, fontSize = 22.sp, fontWeight = FontWeight.Bold, color = Palette.Text)
            if (subtitle != null) Text(subtitle, fontSize = 13.sp, color = Palette.Muted)
        }
    }
}

@Composable
fun SectionTitle(text: String) {
    Text(text, fontSize = 16.sp, fontWeight = FontWeight.SemiBold, color = Palette.Navy, modifier = Modifier.padding(top = 14.dp, bottom = 6.dp))
}

@Composable
fun InfoCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Card(
        modifier = modifier.fillMaxWidth().padding(vertical = 5.dp),
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = Color.White),
        elevation = CardDefaults.cardElevation(defaultElevation = 1.dp),
    ) {
        Column(Modifier.padding(14.dp), content = content)
    }
}

@Composable
fun Pill(text: String, fg: Color, bg: Color) {
    Surface(shape = RoundedCornerShape(50), color = bg) {
        Text(text, color = fg, fontSize = 12.sp, fontWeight = FontWeight.Medium, modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp))
    }
}

@Composable
fun LabelPill(label: String) {
    val (fg, bg) = labelColors(label)
    Pill(label, fg, bg)
}

@Composable
fun Banner(text: String, fg: Color = Palette.Warn, bg: Color = Palette.WarnBg) {
    Surface(shape = RoundedCornerShape(10.dp), color = bg, modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp)) {
        Text(text, color = fg, fontSize = 13.sp, modifier = Modifier.padding(10.dp))
    }
}

@Composable
fun KeyValue(key: String, value: String) {
    Row(Modifier.fillMaxWidth().padding(vertical = 2.dp)) {
        Text(key, color = Palette.Muted, fontSize = 13.sp, modifier = Modifier.weight(1f))
        Text(value, color = Palette.Text, fontSize = 13.sp, fontWeight = FontWeight.Medium, modifier = Modifier.weight(1.3f))
    }
}

@Composable
fun Muted(text: String) {
    Text(text, color = Palette.Muted, fontSize = 12.sp)
}

@Composable
fun ServerNotConfigured() {
    InfoCard {
        Text("Serveur non configuré", fontWeight = FontWeight.Bold, fontSize = 18.sp, color = Palette.Bad)
        Spacer(Modifier.height(6.dp))
        Text(
            "Cet APK a été construit sans API_BASE_URL. Aucune donnée n’est affichée : l’application n’utilise jamais de cours de démonstration. " +
                "Déployez l’API, définissez la variable GitHub API_BASE_URL (HTTPS), puis relancez le workflow « Android APK ».",
            fontSize = 14.sp, color = Palette.Text,
        )
    }
}

@Composable
fun LoadingRow() {
    Row(Modifier.fillMaxWidth().padding(16.dp), horizontalArrangement = Arrangement.Center) {
        CircularProgressIndicator(modifier = Modifier.size(26.dp), strokeWidth = 3.dp)
    }
}

@Composable
fun ErrorCard(message: String, onRetry: () -> Unit) {
    InfoCard {
        Text("Impossible de charger les données", fontWeight = FontWeight.SemiBold, color = Palette.Bad)
        Text(message, fontSize = 13.sp, color = Palette.Text)
        TextButton(onClick = onRetry) { Text("Réessayer") }
    }
}

/** Graphique linéaire simple des clôtures (aucune donnée inventée : seulement les points reçus). */
@Composable
fun LineChart(values: List<Double>, modifier: Modifier = Modifier, color: Color = Palette.Brand) {
    if (values.size < 2) {
        Muted("Historique insuffisant pour tracer un graphique")
        return
    }
    val min = values.minOrNull() ?: 0.0
    val max = values.maxOrNull() ?: 1.0
    val range = if (max - min == 0.0) 1.0 else max - min
    Canvas(modifier = modifier.fillMaxWidth().height(160.dp)) {
        val w = size.width
        val h = size.height
        val stepX = w / (values.size - 1)
        val path = Path()
        values.forEachIndexed { i, v ->
            val x = i * stepX
            val y = (h - ((v - min) / range * (h - 8f)) - 4f).toFloat()
            if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
        }
        drawLine(Palette.Line, Offset(0f, h - 1f), Offset(w, h - 1f), strokeWidth = 2f)
        drawPath(path, color, style = Stroke(width = 4f))
    }
}
