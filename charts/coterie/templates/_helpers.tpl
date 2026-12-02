{{/* Names, labels and images come from the zollo-app library chart (zollo/platform). */}}
{{- define "coterie.name" -}}{{ include "zollo-app.name" . }}{{- end }}
{{- define "coterie.fullname" -}}{{ include "zollo-app.fullname" . }}{{- end }}
{{- define "coterie.chart" -}}{{ include "zollo-app.chart" . }}{{- end }}
{{- define "coterie.labels" -}}{{ include "zollo-app.labels" . }}{{- end }}
{{/* Selector labels for one component: include "coterie.selectorLabels" (list . "backend") */}}
{{- define "coterie.selectorLabels" -}}{{ include "zollo-app.selectorLabels" . }}{{- end }}
{{- define "coterie.tag" -}}{{ include "zollo-app.tag" . }}{{- end }}
{{- define "coterie.backendImage" -}}{{ include "zollo-app.image" (list . .Values.image.backend) }}{{- end }}
{{- define "coterie.frontendImage" -}}{{ include "zollo-app.image" (list . .Values.image.frontend) }}{{- end }}

{{- define "coterie.secretName" -}}
{{- .Values.existingSecret | default (printf "%s-secrets" (include "coterie.fullname" .)) }}
{{- end }}

{{- define "coterie.postgresHost" -}}
{{- if .Values.postgresql.enabled }}
{{- printf "%s-postgres" (include "coterie.fullname" .) }}
{{- else }}
{{- required "externalDatabase.host is required when postgresql.enabled is false" .Values.externalDatabase.host }}
{{- end }}
{{- end }}

{{- define "coterie.postgresPort" -}}
{{- if .Values.postgresql.enabled }}5432{{ else }}{{ .Values.externalDatabase.port }}{{ end }}
{{- end }}

{{- define "coterie.postgresUser" -}}
{{- if .Values.postgresql.enabled }}{{ .Values.postgresql.user }}{{ else }}{{ .Values.externalDatabase.user }}{{ end }}
{{- end }}

{{- define "coterie.postgresDatabase" -}}
{{- if .Values.postgresql.enabled }}{{ .Values.postgresql.database }}{{ else }}{{ .Values.externalDatabase.database }}{{ end }}
{{- end }}

{{/* envFrom shared by the backend and the migration init container */}}
{{- define "coterie.envFrom" -}}
- configMapRef:
    name: {{ include "coterie.fullname" . }}-config
- secretRef:
    name: {{ include "coterie.secretName" . }}
{{- end }}

{{/* Restart pods when the chart-managed config or secret changes */}}
{{- define "coterie.configChecksum" -}}
checksum/config: {{ include (print $.Template.BasePath "/configmap.yaml") . | sha256sum }}
{{- if not .Values.existingSecret }}
checksum/secret: {{ include (print $.Template.BasePath "/secret.yaml") . | sha256sum }}
{{- end }}
{{- end }}
