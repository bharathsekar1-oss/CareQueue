{{/* CareQueue Helm helper templates */}}

{{- define "carequeue.name" -}}
{{- .Chart.Name | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "carequeue.fullname" -}}
{{- printf "%s-%s" .Release.Name .Chart.Name | trunc 63 | trimSuffix "-" }}
{{- end }}

{{- define "carequeue.labels" -}}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: carequeue
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}

{{- define "carequeue.serviceImage" -}}
{{- printf "%s/%s:%s" .Values.global.imageRegistry .image .Values.global.imageTag }}
{{- end }}
