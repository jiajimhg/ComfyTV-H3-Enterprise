export function promptSegments(prompt: string): string[] {
  return prompt.split(/[,，]/).map(s => s.trim()).filter(Boolean)
}

function runStart(segs: string[], tokens: string[]): number {
  if (tokens.length === 0) return -1
  for (let i = 0; i + tokens.length <= segs.length; i++) {
    if (tokens.every((t, j) => segs[i + j].toLowerCase() === t.toLowerCase())) return i
  }
  return -1
}

export function hasToken(prompt: string, token: string): boolean {
  const cleanTok = token.trim()
  if (!cleanTok) return false
  if (prompt.includes('\n')) {
    return prompt.toLowerCase().includes(cleanTok.toLowerCase())
  }
  return runStart(promptSegments(prompt), promptSegments(cleanTok)) >= 0
}

export function toggleToken(prompt: string, token: string): string {
  const cleanTok = token.trim()
  if (!cleanTok) return prompt.trim()

  // Preserve multi-line H3 / storyboard structure without flattening paragraphs
  if (prompt.includes('\n')) {
    const escaped = cleanTok.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
    const rmRe = new RegExp(`(?:\\s*[,，]\\s*${escaped}|${escaped}\\s*[,，]\\s*|\\n${escaped}|${escaped})`, 'i')
    if (prompt.toLowerCase().includes(cleanTok.toLowerCase())) {
      return prompt.replace(rmRe, '').replace(/\n{3,}/g, '\n\n').trim()
    }
    const useCnComma = /[\u4e00-\u9fa5]/.test(prompt) || /[\u4e00-\u9fa5]/.test(cleanTok)
    const joiner = useCnComma ? '，' : ', '
    // If H3 format with overall_soundscape:, append sound tags to overall_soundscape and visual tags to integrated_multimodal_description
    const isSoundTag = /(拟音|声|底噪|音效|配乐|音乐|Foley|sound|music|audio)/i.test(cleanTok)
    if (isSoundTag && /overall_soundscape\s*:/i.test(prompt)) {
      return prompt.replace(/(overall_soundscape\s*:\s*[^\n]*)/i, `$1${joiner}${cleanTok}`)
    }
    if (!isSoundTag && /(integrated_multimodal_description|detailed_description)\s*:/i.test(prompt)) {
      const idx = prompt.search(/\n\s*overall_soundscape\s*:/i)
      if (idx > 0) {
        const before = prompt.slice(0, idx).trimEnd()
        const after = prompt.slice(idx)
        return `${before}${joiner}${cleanTok}${after}`
      }
    }
    return `${prompt.trimEnd()}${joiner}${cleanTok}`
  }

  const segs = promptSegments(prompt)
  const tokens = promptSegments(cleanTok)
  const useCn = /[\u4e00-\u9fa5]/.test(prompt) || /[\u4e00-\u9fa5]/.test(cleanTok)
  const sep = useCn ? '，' : ', '
  if (tokens.length === 0) return segs.join(sep)
  const at = runStart(segs, tokens)
  if (at >= 0) {
    segs.splice(at, tokens.length)
    return segs.join(sep)
  }
  return [...segs, ...tokens].join(sep)
}
