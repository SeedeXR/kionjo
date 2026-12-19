using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace SeedeXR.Kionjo.EditorTools
{
    /// <summary>
    /// The picture track of a draft, written beside its FCP7 XML as &lt;draft&gt;.timeline.json. The Resolve bridge
    /// (Tools~/kionjo_resolve.py) reads it to tag each clip with its shot when it pushes the XML, and keeps a copy to
    /// diff the person's edit against when it pulls a timeline back. Segments are in film order, like the XML's V1.
    /// </summary>
    [Serializable]
    public sealed class TimelineSidecar
    {
        public string draft;
        public string baseName;
        public int fps, width, height;
        public float totalSeconds;
        public List<SidecarSegment> segments = new();

        public static TimelineSidecar From(CutPlan plan, string draftName, string cutFolder)
        {
            var s = new TimelineSidecar
            {
                draft = draftName, baseName = plan.BaseName, fps = plan.Fps, width = plan.Width, height = plan.Height,
                totalSeconds = plan.TotalSeconds,
            };
            foreach (var seg in plan.Segments)
            {
                bool own = seg.Kind == SegmentKind.Video;
                s.segments.Add(new SidecarSegment
                {
                    label = seg.Label, shotId = seg.ShotId, kind = seg.Kind.ToString(),
                    // The same file the XML points at: cards and stills by their generated seg/ file.
                    source = own ? seg.SourcePath : Path.Combine(cutFolder, CutCommandBuilder.SegmentFile(seg)),
                    sourceIn = own ? seg.SourceIn : 0f,
                    duration = seg.Duration, filmStart = seg.FilmStart, lines = new List<string>(seg.Lines),
                });
            }
            return s;
        }

        public string ToJson() => JsonUtility.ToJson(this, true);
    }

    [Serializable]
    public sealed class SidecarSegment
    {
        public string label, shotId, kind, source;
        public float sourceIn, duration, filmStart;
        public List<string> lines = new();
    }
}
