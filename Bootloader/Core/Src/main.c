/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
  ******************************************************************************
  * @attention
  *
  * Copyright (c) 2026 STMicroelectronics.
  * All rights reserved.
  *
  * This software is licensed under terms that can be found in the LICENSE file
  * in the root directory of this software component.
  * If no LICENSE file comes with this software, it is provided AS-IS.
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include "main.h"
#include "usart.h"
#include "usb_device.h"
#include "gpio.h"

/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include "usbd_cdc_if.h"
#include "ymodem_receiver.h"
#include "signed_image.h"
#include "authenticated_boot.h"
#include "bench_public_key.h"
#ifdef F411_ENCRYPTED_ONLY
#include "envelope.h"
#include "monocypher.h"
#include "transport_key.h"
#endif
#include <string.h>
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */

/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */
volatile uint8_t usb_rx_flag = 0;
/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */

static void JumpToApplication(void)
{
  const uint32_t base = 0x08010000U;
  const uint32_t *vectors = (const uint32_t *)base;
  uint32_t stack = vectors[0];
  uint32_t entry = vectors[1];

  if (stack <= 0x20000000U || stack > 0x20020000U || (stack & 7U) ||
      entry < base || entry >= 0x08060000U || !(entry & 1U))
    return;

  __disable_irq();
  SysTick->CTRL = 0;
  SCB->ICSR = SCB_ICSR_PENDSTCLR_Msk;
  SCB->VTOR = base;
  __DSB();
  __ISB();
  __asm volatile ("msr msp, %0\n bx %1" :: "r" (stack), "r" (entry) : "memory");
  __builtin_unreachable();
}

/* Commit the signed sector 7 candidate only after payload readback. */
static int SaveCandidate(const uint8_t *image, uint32_t length, uint32_t crc)
{
  const uint32_t base = 0x08060000U;
  const uint32_t payload = base + 16U;
  if (!signed_image_valid(image, length, bench_public_key) || !candidate_can_be_replaced(image) || HAL_FLASH_Unlock() != HAL_OK)
    return 0;
  FLASH_EraseInitTypeDef erase = {0};
  erase.TypeErase = FLASH_TYPEERASE_SECTORS;
  erase.Sector = FLASH_SECTOR_7;
  erase.NbSectors = 1;
  erase.VoltageRange = FLASH_VOLTAGE_RANGE_3;
  uint32_t failed_sector;
  HAL_StatusTypeDef status = HAL_FLASHEx_Erase(&erase, &failed_sector);
  for (uint32_t offset = 0; status == HAL_OK && offset < length; offset += 4U)
  {
    uint32_t word = UINT32_MAX;
    uint32_t remaining = length - offset;
    memcpy(&word, image + offset, remaining < 4U ? remaining : 4U);
    status = HAL_FLASH_Program(FLASH_TYPEPROGRAM_WORD, payload + offset, word);
  }
  if (status == HAL_OK && memcmp((const void *)payload, image, length) == 0)
  {
    status = HAL_FLASH_Program(FLASH_TYPEPROGRAM_WORD, base + 4U, length);
    if (status == HAL_OK)
      status = HAL_FLASH_Program(FLASH_TYPEPROGRAM_WORD, base + 8U, crc);
    if (status == HAL_OK)
      status = HAL_FLASH_Program(FLASH_TYPEPROGRAM_WORD, base, 0x31475453U);
  }
  else
    status = HAL_ERROR;
  HAL_FLASH_Lock();
  return status == HAL_OK && *(volatile uint32_t *)base == 0x31475453U &&
         *(volatile uint32_t *)(base + 4U) == length &&
         *(volatile uint32_t *)(base + 8U) == crc;
}

/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{

  /* USER CODE BEGIN 1 */

  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  MX_GPIO_Init();
  if (HAL_GPIO_ReadPin(BUTTON_GPIO_Port, BUTTON_Pin) == GPIO_PIN_SET && authenticated_boot_ready())
    JumpToApplication();
  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */


  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_USART2_UART_Init();
  MX_USB_DEVICE_Init();
  /* USER CODE BEGIN 2 */
  uint8_t uart_byte;
  uint8_t uart_reply[YMODEM_REPLY_MAX];
  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
  while (1)
  {
    /* USER CODE END WHILE */

	/* USER CODE BEGIN 3 */
    uint32_t length, crc;
    const uint8_t *candidate = ymodem_pending_save(&length, &crc);
    if (candidate)
    {
      static uint8_t saved[] = "SAVED\n";
      static uint8_t failed[] = "FAILED\n";
#ifdef F411_ENCRYPTED_ONLY
      static uint8_t inner[16384];
      uint32_t inner_crc = 0;
      uint32_t n = envelope_open(inner, candidate, length, bench_public_key,
                                 transport_key, &inner_crc);
      int ok = n && SaveCandidate(inner, n, inner_crc);
      crypto_wipe(inner, sizeof inner);
#else
      int ok = SaveCandidate(candidate, length, crc);
#endif
      uint8_t *response = ok ? saved : failed;
      uint16_t count = ok ? sizeof(saved)-1 : sizeof(failed)-1;
      if (ymodem_uart_active())
        HAL_UART_Transmit(&huart2, response, count, 20);
      else
        CDC_Transmit_FS(response, count);
      ymodem_save_finished();
    }
    if (usb_rx_flag)
    {
      usb_rx_flag = 0;
      HAL_GPIO_TogglePin(LED_GPIO_Port, LED_Pin);
    }
    if (HAL_UART_Receive(&huart2, &uart_byte, 1, 1) == HAL_OK)
    {
      HAL_NVIC_DisableIRQ(OTG_FS_IRQn);
      size_t count = ymodem_uart_feed(uart_byte, uart_reply, HAL_GetTick());
      HAL_NVIC_EnableIRQ(OTG_FS_IRQn);
      if (count)
      {
        HAL_UART_Transmit(&huart2, uart_reply, (uint16_t)count, 20);
        HAL_GPIO_TogglePin(LED_GPIO_Port, LED_Pin);
      }
    }
  }
  /* USER CODE END 3 */
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  /** Configure the main internal regulator output voltage
  */
  __HAL_RCC_PWR_CLK_ENABLE();
  __HAL_PWR_VOLTAGESCALING_CONFIG(PWR_REGULATOR_VOLTAGE_SCALE1);

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  RCC_OscInitStruct.PLL.PLLM = 25;
  RCC_OscInitStruct.PLL.PLLN = 192;
  RCC_OscInitStruct.PLL.PLLP = RCC_PLLP_DIV2;
  RCC_OscInitStruct.PLL.PLLQ = 4;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }

  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV2;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_3) != HAL_OK)
  {
    Error_Handler();
  }
}

/* USER CODE BEGIN 4 */

/* USER CODE END 4 */

/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  __disable_irq();
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}
#ifdef USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */
