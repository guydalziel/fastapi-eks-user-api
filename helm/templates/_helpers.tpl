{{/*
Application name used by Kubernetes labels and object names.
*/}}
{{- define "user-profile-service.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Release-scoped object name.
*/}}
{{- define "user-profile-service.fullname" -}}
{{- printf "%s-%s" .Release.Name (include "user-profile-service.name" .) | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Chart label value.
*/}}
{{- define "user-profile-service.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Selector labels. Keep these stable after first install.
*/}}
{{- define "user-profile-service.selectorLabels" -}}
app.kubernetes.io/name: {{ include "user-profile-service.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Common object labels.
*/}}
{{- define "user-profile-service.labels" -}}
helm.sh/chart: {{ include "user-profile-service.chart" . }}
{{ include "user-profile-service.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- with .Values.commonLabels }}
{{ toYaml . }}
{{- end }}
{{- end }}

{{/*
ServiceAccount name.
*/}}
{{- define "user-profile-service.serviceAccountName" -}}
{{- $serviceAccount := .Values.serviceAccount | default dict -}}
{{- default (include "user-profile-service.name" .) $serviceAccount.name }}
{{- end }}

{{/*
Container image reference.
*/}}
{{- define "user-profile-service.image" -}}
{{- $container := .Values.container | default dict -}}
{{- $image := get $container "image" | default dict -}}
{{- $repository := required "container.image.repository is required" (get $image "repository") -}}
{{- $tag := get $image "tag" | default .Chart.AppVersion | toString -}}
{{- $digest := get $image "digest" | default "" -}}
{{- if $digest -}}
{{- printf "%s@%s" $repository $digest -}}
{{- else -}}
{{- printf "%s:%s" $repository $tag -}}
{{- end -}}
{{- end }}

{{/*
Render a probe after removing the chart-only enabled flag.
*/}}
{{- define "user-profile-service.probe" -}}
{{- omit . "enabled" | toYaml }}
{{- end }}
