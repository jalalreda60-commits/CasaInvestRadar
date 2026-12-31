package ma.casainvestradar.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

object Palette {
    val Brand = Color(0xFF0E7C66)
    val BrandSoft = Color(0xFFE3F2EE)
    val Navy = Color(0xFF1F3A5F)
    val Bg = Color(0xFFF6F8FB)
    val Text = Color(0xFF17212B)
    val Muted = Color(0xFF5B6B7F)
    val Line = Color(0xFFE3E8EF)
    val Good = Color(0xFF1E7F4F)
    val GoodBg = Color(0xFFE6F4EC)
    val Warn = Color(0xFF9A6700)
    val WarnBg = Color(0xFFFFF4DB)
    val Bad = Color(0xFFB42318)
    val BadBg = Color(0xFFFDECEA)
    val Info = Color(0xFF1D5FA8)
    val InfoBg = Color(0xFFE8F1FB)
    val Neutral = Color(0xFF475467)
    val NeutralBg = Color(0xFFEEF1F5)
}

@Composable
fun CasaTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = lightColorScheme(
            primary = Palette.Brand,
            onPrimary = Color.White,
            primaryContainer = Palette.BrandSoft,
            secondary = Palette.Navy,
            background = Palette.Bg,
            onBackground = Palette.Text,
            surface = Color.White,
            onSurface = Palette.Text,
            surfaceVariant = Palette.NeutralBg,
            outline = Palette.Line,
        ),
        content = content,
    )
}

/** Couleurs des libellés de décision. */
fun labelColors(label: String): Pair<Color, Color> = when (label) {
    "Étudier l’entrée" -> Palette.Good to Palette.GoodBg
    "Surveiller", "Idée provisoire" -> Palette.Info to Palette.InfoBg
    "Attendre", "Réduire" -> Palette.Warn to Palette.WarnBg
    "À revalider", "Sortie à examiner", "Sources contradictoires", "Corrigée / retirée" -> Palette.Bad to Palette.BadBg
    "Confirmée", "Conserver", "officiel" -> Palette.Good to Palette.GoodBg
    "À confirmer", "presse" -> Palette.Info to Palette.InfoBg
    else -> Palette.Neutral to Palette.NeutralBg
}
