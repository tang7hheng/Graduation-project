import { computed, ref } from 'vue'
import { getDatasets } from '../api'

export const datasets = ref([])
export const totalUniqueVideos = ref(0)
export const currentDatasetId = ref(1)
export const loadingDatasets = ref(false)

export const currentDataset = computed(() => {
  if (currentDatasetId.value === 0) {
    return {
      id: 0,
      name: '全部样本库合并视图',
      video_count: totalUniqueVideos.value,
      is_default: false,
      is_merged: true,
    }
  }
  return (
    datasets.value.find((d) => d.id === currentDatasetId.value) || {
      id: 1,
      name: '默认总样本库',
      video_count: 0,
      is_default: true,
      is_merged: false,
    }
  )
})

export async function loadDatasets() {
  loadingDatasets.value = true
  try {
    const res = await getDatasets()
    datasets.value = res?.items || []
    totalUniqueVideos.value = res?.total_unique_videos || 0
    if (
      currentDatasetId.value > 0 &&
      !datasets.value.some((d) => d.id === currentDatasetId.value)
    ) {
      currentDatasetId.value = 1
    }
    return datasets.value
  } catch (err) {
    console.error('加载样本库列表失败', err)
    return datasets.value
  } finally {
    loadingDatasets.value = false
  }
}

export function setDataset(id) {
  currentDatasetId.value = Number(id)
}
