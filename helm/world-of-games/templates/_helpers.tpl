{{- define "world-of-games.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" -}}
{{- end -}}

{{- define "world-of-games.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- $name := default .Chart.Name .Values.nameOverride -}}
{{- if contains $name .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}
{{- end -}}

{{- define "world-of-games.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" }}
app.kubernetes.io/name: {{ include "world-of-games.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end -}}

{{- define "world-of-games.selectorLabels" -}}
app.kubernetes.io/name: {{ include "world-of-games.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end -}}

{{- define "world-of-games.databasePassword" -}}
valueFrom:
  secretKeyRef:
    name: {{ .Values.database.existingSecret }}
    key: {{ .Values.database.passwordKey }}
{{- end -}}

{{- define "world-of-games.databaseRootPassword" -}}
valueFrom:
  secretKeyRef:
    name: {{ .Values.database.existingSecret }}
    key: {{ .Values.database.rootPasswordKey }}
{{- end -}}

{{- define "world-of-games.databaseHost" -}}
{{- default (printf "%s-mysql" (include "world-of-games.fullname" .)) .Values.database.host -}}
{{- end -}}

{{- define "world-of-games.scoreServiceHost" -}}
{{- default (printf "%s-scores" (include "world-of-games.fullname" .)) .Values.games.scoreService.host -}}
{{- end -}}

{{- define "world-of-games.scoreServicePort" -}}
{{- default .Values.scores.service.port .Values.games.scoreService.port -}}
{{- end -}}

{{- define "world-of-games.imagePullSecrets" -}}
{{- with .Values.imagePullSecrets }}
imagePullSecrets:
  {{- toYaml . | nindent 2 }}
{{- end }}
{{- end -}}
